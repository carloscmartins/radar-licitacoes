"""RAG sob demanda dos editais: PNCP -> texto -> trechos -> embeddings -> pgvector -> LLM.

Só é indexado o edital que alguém abre na aba "Pergunte ao edital" (cabe no plano free do Supabase).
Lê apenas Edital, Termo de Referência e Projeto Básico (os outros ~10 arquivos de cada licitação
são comprovantes e avisos). O PDF não é guardado: baixa, extrai o texto e descarta.

Env: DATABASE_URL_RAG (usuário radar_rag: lê e grava só edital_chunks/edital_indexacao),
     OPENROUTER_API_KEY, OPENROUTER_MODEL (opcional), OPENROUTER_MODEL_RESERVA (opcional)
"""
import io
import json
import os
import re
import time
import unicodedata
import zipfile
import xml.etree.ElementTree as ET

import psycopg2
import psycopg2.extras
import requests
from pypdf import PdfReader

API_PNCP = "https://pncp.gov.br/api/pncp/v1"
TIPOS_LIDOS = {"edital", "termo de referencia", "projeto basico"}
MAX_MB = 20            # arquivos maiores costumam ser plantas/fotos escaneadas: pula
MAX_DOCUMENTOS = 5     # os mais recentes (retificações vêm por último)
TAM_TRECHO = 1200      # caracteres por trecho
SOBREPOSICAO = 200     # repete o fim do trecho anterior para não cortar uma regra ao meio
TOP_K = 6              # trechos enviados ao LLM por pergunta
CONTINUACAO = 600      # chars do trecho SEGUINTE anexados a cada trecho achado (frase cortada no fim)
MIN_CARACTERES = 300   # abaixo disso o PDF é imagem escaneada (sem texto extraível)
MODELO_EMBEDDING = "intfloat/multilingual-e5-small"   # 384 dims, bom em português
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


def _norm(texto):
    t = unicodedata.normalize("NFKD", (texto or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c)).strip()


# ---------------------------------------------------------------- PNCP

def _get(url, **kw):
    """GET com retry: a API pública devolve 429 (sem Retry-After) e 5xx de vez em quando."""
    for tentativa in range(4):
        try:
            r = requests.get(url, timeout=90, **kw)
            if r.status_code != 429 and r.status_code < 500:
                return r
        except requests.RequestException:
            if tentativa == 3:
                raise
        time.sleep(5 * 2 ** tentativa)
    r.raise_for_status()
    return r


def listar_documentos(cnpj, ano, sequencial):
    r = _get(f"{API_PNCP}/orgaos/{cnpj}/compras/{ano}/{sequencial}/arquivos")
    if r.status_code == 204:
        return []
    r.raise_for_status()
    return r.json()


def escolher_documentos(docs):
    """Só Edital / TR / Projeto Básico ativos, do mais recente para o mais antigo."""
    uteis = [d for d in docs if d.get("statusAtivo", True) and _norm(d.get("tipoDocumentoNome")) in TIPOS_LIDOS]
    uteis.sort(key=lambda d: d.get("dataPublicacaoPncp") or "", reverse=True)
    return uteis[:MAX_DOCUMENTOS]


def baixar(url):
    """Baixa até MAX_MB; devolve None se passar do limite."""
    r = _get(url, stream=True)
    r.raise_for_status()
    partes, total = [], 0
    for bloco in r.iter_content(1 << 16):
        total += len(bloco)
        if total > MAX_MB * 1_000_000:
            r.close()
            return None
        partes.append(bloco)
    return b"".join(partes)


# ---------------------------------------------------------------- extração de texto

def _paginas_pdf(dados):
    leitor = PdfReader(io.BytesIO(dados))
    for i, pagina in enumerate(leitor.pages, start=1):
        try:
            yield i, pagina.extract_text() or ""
        except Exception:                 # página corrompida não derruba o documento inteiro
            yield i, ""


def _texto_docx(dados):
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        raiz = ET.fromstring(z.read("word/document.xml"))
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    return "\n".join("".join(t.text or "" for t in p.iter(f"{w}t")) for p in raiz.iter(f"{w}p"))


def extrair(titulo, dados, profundidade=0):
    """Bytes de um arquivo -> [(documento, pagina, texto)]. Aceita PDF, DOCX e ZIP com PDF/DOCX dentro."""
    if dados[:4] == b"%PDF":
        return [(titulo, p, t) for p, t in _paginas_pdf(dados)]
    if dados[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(dados)) as z:
            nomes = z.namelist()
            if "word/document.xml" in nomes:
                return [(titulo, None, _texto_docx(dados))]
            if profundidade > 0:          # ZIP dentro de ZIP: para por aqui
                return []
            saida = []
            for nome in nomes:
                if nome.lower().endswith((".pdf", ".docx")) and z.getinfo(nome).file_size <= MAX_MB * 1_000_000:
                    saida += extrair(f"{titulo} / {nome.rsplit('/', 1)[-1]}", z.read(nome), profundidade + 1)
            return saida
    return []                             # .doc antigo, planilha, imagem: fora do escopo


def fatiar(paginas):
    """[(documento, pagina, texto)] -> trechos de ~TAM_TRECHO caracteres com sobreposição, sem cortar palavra."""
    trechos = []
    for documento, pagina, texto in paginas:
        texto = re.sub(r"[ \t]+", " ", texto)
        texto = re.sub(r"\s*\n\s*", "\n", texto).strip()
        inicio = 0
        while inicio < len(texto):
            fim = min(inicio + TAM_TRECHO, len(texto))
            if fim < len(texto):
                corte = texto.rfind(" ", inicio + TAM_TRECHO // 2, fim)
                fim = corte if corte > 0 else fim
            pedaco = texto[inicio:fim].strip()
            if len(pedaco) > 40:          # descarta rodapés e números de página soltos
                trechos.append({"documento": documento, "pagina": pagina, "trecho": pedaco})
            if fim >= len(texto):
                break
            inicio = max(fim - SOBREPOSICAO, inicio + 1)
    return trechos


# ---------------------------------------------------------------- embeddings

class Embeddings:
    """multilingual-e5 pede os prefixos "passage: " (trechos) e "query: " (perguntas)."""

    def __init__(self, modelo=MODELO_EMBEDDING):
        from sentence_transformers import SentenceTransformer   # import pesado: só quando usar
        self.modelo = SentenceTransformer(modelo, device="cpu")

    def trechos(self, textos):
        return self.modelo.encode([f"passage: {t}" for t in textos], batch_size=32,
                                  normalize_embeddings=True, show_progress_bar=False).tolist()

    def pergunta(self, texto):
        return self.modelo.encode(f"query: {texto}", normalize_embeddings=True).tolist()


def _vetor(v):
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


# ---------------------------------------------------------------- banco

def conectar():
    return psycopg2.connect(os.environ["DATABASE_URL_RAG"])


def status(conn, numero):
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("select * from edital_indexacao where numero_controle_pncp = %s", (numero,))
        return cur.fetchone()


def _registrar(conn, numero, situacao, documentos=None, n_trechos=0, detalhe=None):
    with conn.cursor() as cur:
        cur.execute("""
            insert into edital_indexacao (numero_controle_pncp, status, documentos, n_trechos, detalhe, indexado_em)
            values (%s, %s, %s, %s, %s, now())
            on conflict (numero_controle_pncp) do update
              set status = excluded.status, documentos = excluded.documentos, n_trechos = excluded.n_trechos,
                  detalhe = excluded.detalhe, indexado_em = now()
        """, (numero, situacao, json.dumps(documentos or [], ensure_ascii=False), n_trechos, detalhe))


def indexar(conn, contratacao, emb, progresso=print):
    """Lê o edital de uma contratação (linha da silver) e grava trechos + embeddings. Devolve o status."""
    numero = contratacao["numero_controle_pncp"]
    try:
        progresso("Listando os arquivos no PNCP…")
        docs = escolher_documentos(listar_documentos(
            contratacao["orgao_cnpj"], contratacao["ano_compra"], contratacao["sequencial_compra"]))
        if not docs:
            _registrar(conn, numero, "sem_documentos", detalhe="nenhum Edital/TR/Projeto Básico publicado no PNCP")
            conn.commit()
            return status(conn, numero)

        paginas, lidos = [], []
        for d in docs:
            titulo = d.get("titulo") or d.get("tipoDocumentoNome")
            progresso(f"Baixando {d.get('tipoDocumentoNome')}: {titulo}")
            dados = baixar(d["url"])
            if dados is None:
                lidos.append({"titulo": titulo, "tipo": d.get("tipoDocumentoNome"), "ignorado": f"> {MAX_MB} MB"})
                continue
            extraido = extrair(titulo, dados)
            paginas += extraido
            lidos.append({"titulo": titulo, "tipo": d.get("tipoDocumentoNome"), "paginas": len(extraido)})

        if sum(len(t) for _, _, t in paginas) < MIN_CARACTERES:
            _registrar(conn, numero, "sem_texto", lidos,
                       detalhe="arquivos sem texto extraível (PDF escaneado como imagem ou formato não suportado)")
            conn.commit()
            return status(conn, numero)

        trechos = fatiar(paginas)
        progresso(f"Gerando embeddings de {len(trechos)} trechos…")
        vetores = emb.trechos([t["trecho"] for t in trechos])

        progresso("Gravando no banco…")
        with conn.cursor() as cur:
            cur.execute("delete from edital_chunks where numero_controle_pncp = %s", (numero,))
            psycopg2.extras.execute_values(cur, """
                insert into edital_chunks (numero_controle_pncp, documento, pagina, trecho, embedding) values %s
            """, [(numero, t["documento"], t["pagina"], t["trecho"], _vetor(v)) for t, v in zip(trechos, vetores)],
                template="(%s, %s, %s, %s, %s::vector)", page_size=200)
        for d in lidos:
            d["trechos"] = sum(1 for t in trechos if t["documento"].startswith(d["titulo"]))
        _registrar(conn, numero, "ok", lidos, len(trechos))
        conn.commit()
        return status(conn, numero)
    except Exception as e:
        conn.rollback()
        _registrar(conn, numero, "erro", detalhe=f"{type(e).__name__}: {e}"[:500])
        conn.commit()
        raise


# Busca híbrida dentro de UM edital: ranking por similaridade (pgvector, cosseno) + ranking por palavras,
# fundidos por Reciprocal Rank Fusion: score = Σ 1/(60 + posição).
# Ranking por palavras: cada radical da pergunta (full-text em português) e cada PAR de radicais vizinhos
# ("prazo de entrega" como expressão, respeitando a distância) vale ln(1 + N/df) — o que é raro NAQUELE
# edital pesa mais ("validade" > "proposta", que aparece em todo lugar; "qual", "tem" quase nada).
# Testado num edital real: só embeddings erravam "atestado", "validade da proposta", "subcontratar"
# e "prazo de entrega". A barra vira espaço igual à coluna busca (ver schema.sql).
SQL_BUSCA_HIBRIDA = """
with
  trechos as (
    select id, busca, embedding from edital_chunks where numero_controle_pncp = %(numero)s
  ),
  lexemas as (
    select u.lexeme, u.positions[1] as pos
    from unnest(to_tsvector('portuguese', translate(%(texto)s, '/\\', '  '))) as u
  ),
  termos as (
    select quote_literal(lexeme)::tsquery as tq from lexemas
    union
    select (quote_literal(lexeme) || ' <' || (prox_pos - pos) || '> ' || quote_literal(prox))::tsquery
    from (select lexeme, pos, lead(lexeme) over (order by pos) as prox,
                 lead(pos) over (order by pos) as prox_pos
          from lexemas) as vizinhos
    where prox is not null
  ),
  peso as (
    select termos.tq, ln(1 + (select count(*) from trechos)::numeric / count(*)) as idf
    from termos join trechos on trechos.busca @@ termos.tq
    group by termos.tq
  ),
  por_vetor as (
    select id, row_number() over (order by embedding <=> %(q)s::vector) as pos
    from trechos
    order by embedding <=> %(q)s::vector
    limit 20
  ),
  por_palavra as (
    select trechos.id, row_number() over (order by sum(peso.idf) desc) as pos
    from trechos join peso on trechos.busca @@ peso.tq
    group by trechos.id
    order by sum(peso.idf) desc
    limit 20
  )
select c.documento, c.pagina, c.trecho, s.documento as seg_documento, s.pagina as seg_pagina,
       left(s.trecho, %(seg)s) as seg_trecho,
       coalesce(1.0 / (60 + v.pos), 0) + coalesce(1.0 / (60 + w.pos), 0) as score,
       v.pos as pos_vetor, w.pos as pos_palavra
from por_vetor v
full join por_palavra w using (id)
join edital_chunks c on c.id = coalesce(v.id, w.id)
-- o trecho seguinte (gravados em ordem, ids crescentes): a frase que acaba no fim de um trecho ou de
-- uma página continua nele. Num edital real, "O custo estimado total da" terminava a p. 9 e o valor
-- ficava no trecho de fora da busca.
left join lateral (
  select n.documento, n.pagina, n.trecho from edital_chunks n
  where n.numero_controle_pncp = c.numero_controle_pncp and n.id > c.id
  order by n.id limit 1
) s on true
order by score desc
limit %(k)s
"""


def _com_continuacao(t):
    """Junta ao trecho o começo do seguinte, sem repetir a sobreposição e marcando a página se ela mudou."""
    t = dict(t)
    seg = t.pop("seg_trecho", None)
    doc, pag = t.pop("seg_documento", None), t.pop("seg_pagina", None)
    if seg:
        if doc == t["documento"] and pag == t["pagina"]:
            seg = seg[SOBREPOSICAO:]          # mesmo documento e página: os primeiros chars já estão no trecho
            t["trecho"] += (" " + seg) if seg else ""
        else:
            onde = f"{doc}, p. {pag}" if pag else f"{doc}"
            t["trecho"] += f"\n[continua em {onde}] {seg}"
    return t


def buscar(conn, numero, pergunta, emb, k=TOP_K):
    """Os k trechos mais relevantes para a pergunta, só deste edital (busca híbrida, ver SQL_BUSCA_HIBRIDA),
    cada um com o começo do trecho seguinte."""
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(SQL_BUSCA_HIBRIDA, {"q": _vetor(emb.pergunta(pergunta)), "texto": pergunta,
                                        "numero": numero, "k": k, "seg": SOBREPOSICAO + CONTINUACAO})
        return [_com_continuacao(t) for t in cur.fetchall()]


# ---------------------------------------------------------------- resposta (LLM)

INSTRUCOES = """Você é um analista de licitações públicas brasileiras (Lei 14.133/2021) ajudando uma empresa
a entender um edital. Responda em português, de forma direta, usando SOMENTE os trechos fornecidos.
Regras:
- Cite a fonte de cada afirmação no formato [documento, p. N] (ou [documento] se não houver página).
- Se os trechos não trazem a resposta, diga exatamente: "Não encontrei isso nos trechos do edital que li."
  e sugira onde procurar (ex.: anexo, termo de referência). Nunca complete com conhecimento geral.
- Os "Dados do cadastro no PNCP" (valor estimado, prazo da proposta) também valem como fonte: cite [PNCP].
- Um trecho pode terminar com "[continua em documento, p. N]": o que vem depois é dessa outra página.
- Se perguntarem se "compensa", "vale a pena" ou se devem participar: não decida pela empresa. Liste o que
  os trechos mostram e pesa na decisão (valor, prazos, exigências de habilitação, garantias, penalidades,
  local de entrega) e diga o que a empresa precisa avaliar do lado dela (custo, capacidade, documentos).
- Não invente valores, prazos, artigos de lei ou exigências.
- Termine com: "Confira no edital antes de decidir." """


def _data(v):
    """Timestamp (UTC) do app -> "dd/mm/aaaa hh:mm" em Brasília."""
    if v is None or str(v) in ("NaT", "None", ""):
        return "não informado"
    try:
        from zoneinfo import ZoneInfo
        import pandas as pd
        return pd.Timestamp(v).tz_convert(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return str(v)


def responder(pergunta, trechos, contratacao):
    """Devolve (resposta, modelo_usado), ou (None, None) se não houver chave do OpenRouter."""
    chave = os.getenv("OPENROUTER_API_KEY")
    if not chave:
        return None, None                 # sem LLM configurado: o app mostra só os trechos
    contexto = "\n\n".join(
        f"[{t['documento']}{', p. ' + str(t['pagina']) if t['pagina'] else ''}]\n{t['trecho']}" for t in trechos)
    valor = contratacao.get("valor_estimado")
    valor = (f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
             if valor else "não informado (orçamento sigiloso ou não cadastrado)")
    cabecalho = (f"Dados do cadastro no PNCP: {contratacao.get('modalidade')} — {contratacao.get('orgao_nome')} "
                 f"({contratacao.get('municipio')}/{contratacao.get('uf')}). Objeto: {contratacao.get('objeto')}. "
                 f"Valor estimado total: {valor}. Fim do prazo para propostas: "
                 f"{_data(contratacao.get('data_encerramento'))}. Situação: {contratacao.get('situacao')}.")
    modelos = [m for m in (os.getenv("OPENROUTER_MODEL", "google/gemma-4-31b-it:free"),
                           os.getenv("OPENROUTER_MODEL_RESERVA", "openrouter/free")) if m]
    r = requests.post(OPENROUTER_URL, timeout=120, headers={
        "Authorization": f"Bearer {chave}",
        "X-Title": "Radar de Licitacoes",
    }, json={
        "models": modelos,                # o OpenRouter tenta o segundo se o primeiro estiver indisponível
        "temperature": 0.1,
        "messages": [
            {"role": "system", "content": INSTRUCOES},
            {"role": "user", "content": f"{cabecalho}\n\nTrechos do edital:\n{contexto}\n\nPergunta: {pergunta}"},
        ],
    })
    r.raise_for_status()
    corpo = r.json()
    return corpo["choices"][0]["message"]["content"].strip(), corpo.get("model")
