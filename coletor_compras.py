"""Coletor Compras.gov.br -> agregados mensais "o que o governo compra" (aba Mercado do app).

Lê os ITENS das contratações (Lei 14.133) da API de dados abertos do Compras.gov.br e grava só
agregados por mês × UF × categoria do catálogo (CATMAT/CATSER). Item a item não cabe no Supabase free:
são ~180 mil itens por mês (~7 mil linhas agregadas). Um mês leva ~10 min (dia a dia, 2 passadas).

Uso:  python coletor_compras.py --de 2024-01 --ate 2024-12   # carga histórica (~10 min por mês)
      python coletor_compras.py --de 2026-11 --ate 2026-11 --dry-run   # só gera CSV local
      python coletor_compras.py                                         # mês passado e o atual
Env:  SUPABASE_URL, SUPABASE_KEY (service_role) — não precisa no --dry-run
Doc:  https://dadosabertos.compras.gov.br/swagger-ui/index.html (spec em /v3/api-docs)

Cobertura: só o que passou pelo sistema Compras.gov.br (governo federal + estados e municípios que
usam o sistema). Não é o Brasil inteiro como o PNCP; serve para tendência, categoria e sazonalidade.
"""
import argparse, calendar, csv, os, sys, time
from collections import defaultdict
from datetime import date, datetime
from zoneinfo import ZoneInfo
import requests

API = "https://dadosabertos.compras.gov.br"
ITENS = "/modulo-contratacoes/2_consultarItensContratacoes_PNCP_14133"
BRT = ZoneInfo("America/Sao_Paulo")
# Valor ESTIMADO acima disto sai da soma (o item continua contado em "itens"). Achados em mar/2025:
# carro-pipa com R$ 36 milhões por m³ (total no campo do unitário), dezenas de contratações do Exército
# repetindo a estimativa do programa inteiro (R$ 262 mi cada), água e esgoto com R$ 10,5 bi num item.
# Só o grupo "distribuição de água" somava R$ 41 bi de R$ 79 bi do mês. O log lista os descartados.
VALOR_MAX_ITEM = 100_000_000
# Valor HOMOLOGADO (resultado da disputa) é mais confiável: teto maior, só contra erro grosseiro.
# Ex. real: medicamento da Novartis homologado em R$ 346 mi.
VALOR_MAX_RESULTADO = 500_000_000
PASSADAS = (400, 300)   # tamanhos de página das duas passadas por dia (ver itens_do_mes)
TOP_VENCEDORES = 30     # fornecedores guardados por categoria e mês (o resto vira "Demais fornecedores")
TOP_POR_PRODUTO = 5     # fornecedores guardados por produto (PDM) e mês, para a aba "Para quem vender"
DEMAIS = "DEMAIS"       # cnpj da linha que soma os fornecedores fora do top
JANELA_MESES = 2        # execução sem --de refaz os 2 meses anteriores + o atual (resultados chegam depois)


def get(caminho, params):
    for tentativa in range(5):
        try:
            r = requests.get(API + caminho, params=params, timeout=120)
            if r.status_code != 429 and r.status_code < 500:
                r.raise_for_status()
                return r.json()
        except requests.RequestException:
            if tentativa == 4:
                raise
        time.sleep(10 * 2 ** tentativa)  # 10s, 20s, 40s, 80s
    r.raise_for_status()


def paginas(caminho, params, tamanho=500):
    """Percorre todas as páginas. As tabelas de catálogo não aceitam tamanhoPagina (fixo em 500)."""
    pagina = 1
    while True:
        p = {**params, "pagina": pagina} | ({"tamanhoPagina": tamanho} if tamanho else {})
        corpo = get(caminho, p)
        yield from corpo.get("resultado") or []
        total = corpo.get("totalPaginas") or 0
        if pagina % 50 == 0:
            print(f"  página {pagina}/{total}", flush=True)
        if pagina >= total:
            return
        pagina += 1
        time.sleep(0.3)


def dimensoes():
    """UASG -> UF; classe de material -> grupo; grupo de serviço -> divisão (nomes do catálogo)."""
    uf = {}
    for status in ("true", "false"):  # UASG desativada hoje ainda aparece em compra antiga
        for u in paginas("/modulo-uasg/1_consultarUasg", {"statusUasg": status}, tamanho=None):
            uf[str(u["codigoUasg"])] = u.get("siglaUf")
    material = {c["codigoClasse"]: (c["codigoGrupo"], c["nomeGrupo"], c["nomeClasse"])
                for c in paginas("/modulo-material/2_consultarClasseMaterial", {}, tamanho=None)}
    servico = {g["codigoGrupo"]: (g["codigoDivisao"], g["nomeDivisao"], g["nomeGrupo"])
               for g in paginas("/modulo-servico/3_consultarGrupoServico", {}, tamanho=None)}
    print(f"dimensões: {len(uf)} UASGs, {len(material)} classes de material, {len(servico)} grupos de serviço")
    return uf, material, servico


def limpar(nome):
    return " ".join((nome or "").split()).capitalize() or None  # o catálogo tem espaços duplos e CAIXA ALTA


def categoria(item, material, servico):
    """(tipo, cod_categoria, categoria, cod_subcategoria, subcategoria)."""
    if item.get("materialOuServico") == "M":
        cod = item.get("codigoClasse")
        g = material.get(cod)
        return ("M", g[0], limpar(g[1]), cod, limpar(g[2])) if g else ("M", None, None, cod, None)
    cod = item.get("codigoGrupo")
    g = servico.get(cod)
    return ("S", g[0], limpar(g[1]), cod, limpar(g[2])) if g else ("S", None, None, cod, None)


def itens_do_mes(ano, mes, stats):
    """Itens incluídos no PNCP no mês, consultados DIA A DIA, por dois motivos medidos na API:
    - dataInclusaoPncpFinal é EXCLUSIVA ("12 a 12" devolve 0; "12 a 13" devolve só o dia 12);
    - a paginação fica lenta no fundo de janelas grandes (mês de 2024: pág. 1 em 2 s, pág. 300 em 28 s;
      uma janela de um dia tem ~15 páginas e responde em décimos de segundo).
    A paginação da API NÃO tem ordem estável: o mesmo item volta repetido (um item de carro-pipa do
    Exército veio 1.725 vezes num dia de nov/2024 e inflou PE em R$ 450 bi) e outros nunca aparecem, e o
    conjunto muda com o tamanho da página. Medido em 3 dias (2024, 2025, 2026): a união das passadas de
    400 e 300 chegou ao máximo de itens distintos em todos. Por isso: duas passadas por dia + dedup por
    idCompraItem, dia a dia (cada item tem uma só data de inclusão, então não se repete entre dias e a
    memória fica em ~1 dia de itens). `stats` recebe "recebidos" e "extras" (achados só na 2ª passada)."""
    for dia in range(1, calendar.monthrange(ano, mes)[1] + 1):
        d = date(ano, mes, dia)
        params = {"dataInclusaoPncpInicial": d.isoformat(),
                  "dataInclusaoPncpFinal": date.fromordinal(d.toordinal() + 1).isoformat()}
        do_dia = {}
        for passada, tamanho in enumerate(PASSADAS):
            for it in paginas(ITENS, params, tamanho=tamanho):
                stats["recebidos"] += 1
                chave = it.get("idCompraItem")
                if chave not in do_dia:
                    do_dia[chave] = it
                    stats["extras"] += passada > 0
        yield from do_dia.values()


def top_vencedores(venc, mes):
    """Por (tipo, categoria): os TOP_VENCEDORES fornecedores por valor homologado + uma linha "demais".
    Todos os fornecedores de todas as categorias não caberiam no Supabase free."""
    por_cat = defaultdict(list)
    for (tipo, cod_cat, cnpj), a in venc.items():
        por_cat[(tipo, cod_cat)].append((cnpj, a))
    linhas = []
    for (tipo, cod_cat), lista in por_cat.items():
        lista.sort(key=lambda x: x[1]["valor"], reverse=True)
        base = {"mes": mes, "tipo": tipo, "cod_categoria": cod_cat}
        for cnpj, a in lista[:TOP_VENCEDORES]:
            linhas.append({**base, "cnpj": cnpj, "fornecedor": a["nome"], "fornecedores": 1, "itens": a["itens"],
                           "compras": len(a["compras"]), "valor_homologado": round(a["valor"], 2)})
        resto = lista[TOP_VENCEDORES:]
        if resto:
            linhas.append({**base, "cnpj": DEMAIS, "fornecedor": "Demais fornecedores", "fornecedores": len(resto),
                           "itens": sum(a["itens"] for _, a in resto),
                           "compras": len(set().union(*(a["compras"] for _, a in resto))),
                           "valor_homologado": round(sum(a["valor"] for _, a in resto), 2)})
    return linhas


def top_por_produto(venc_pdm, mes):
    """Por produto do catálogo (PDM): os TOP_POR_PRODUTO fornecedores por valor homologado.
    Base da aba "Para quem vender" (quem ganha contratos de PÃO, MACARRÃO...). Sem linha "demais":
    a pergunta é "quem vende isso", não "quanto do mercado"."""
    por_pdm = defaultdict(list)
    for (pdm, cnpj), a in venc_pdm.items():
        por_pdm[pdm].append((cnpj, a))
    linhas = []
    for pdm, lista in por_pdm.items():
        lista.sort(key=lambda x: x[1]["valor"], reverse=True)
        linhas += [{"mes": mes, "cod_pdm": pdm, "cnpj": cnpj, "itens": a["itens"],
                    "valor_homologado": round(a["valor"], 2)} for cnpj, a in lista[:TOP_POR_PRODUTO]]
    return linhas


def agregar_mes(ano, mes, uf, material, servico):
    """Agrega o mês. Devolve dict com as linhas de cada tabela:
    compras (gold_compras_mensal), vencedores (gold_vencedores_mensal), produtos (gold_vencedores_produto),
    dim_produto e dim_fornecedor (nomes, para não repetir texto em cada linha)."""
    ini = date(ano, mes, 1)
    acc = defaultdict(lambda: {"itens": 0, "valor_estimado": 0.0, "compras": set()})
    venc_pdm = defaultdict(lambda: {"itens": 0, "valor": 0.0})
    nome_pdm, nome_forn = {}, {}
    # vencedores: o item homologado já traz o fornecedor (codFornecedor) e o valor do resultado,
    # no mesmo registro que tem a categoria — sem chamada extra à API de resultados
    venc = defaultdict(lambda: {"nome": None, "itens": 0, "valor": 0.0, "compras": set()})
    n = descartados = 0
    acima = []                            # para o log: itens com valor estimado acima do teto
    sem_codigo = []                       # para o log: itens sem classe/grupo no catálogo
    stats = {"recebidos": 0, "extras": 0}
    for it in itens_do_mes(ano, mes, stats):
        n += 1
        tipo, cc, cn, sc, sn = categoria(it, material, servico)
        chave = (ini.isoformat(), uf.get(str(it.get("unidadeOrgaoCodigoUnidade"))), tipo, cc, cn, sc, sn)
        a = acc[chave]
        a["itens"] += 1
        a["compras"].add(it.get("idCompra"))
        v = it.get("valorTotal") or 0
        if v > VALOR_MAX_ITEM:
            descartados += 1
            acima.append((v, it.get("idContratacaoPNCP"), it.get("descricaoResumida") or ""))
        else:
            a["valor_estimado"] += v
            if cn is None:
                sem_codigo.append((v, it.get("descricaoResumida") or ""))
        fornecedor = it.get("codFornecedor")
        vr = it.get("valorTotalResultado") or 0
        if fornecedor and 0 < vr <= VALOR_MAX_RESULTADO:
            b = venc[(tipo, cc, str(fornecedor))]
            b["nome"] = b["nome"] or " ".join((it.get("nomeFornecedor") or "").split())
            b["itens"] += 1
            b["valor"] += vr
            b["compras"].add(it.get("idCompra"))
            pdm = it.get("codigoPdm")
            if pdm and str(pdm).isdigit():        # só materiais têm PDM (produto: PÃO, MACARRÃO...)
                p = venc_pdm[(int(pdm), str(fornecedor))]
                p["itens"] += 1
                p["valor"] += vr
                nome_pdm.setdefault(int(pdm), " ".join((it.get("nomePdm") or "").split()))
                nome_forn.setdefault(str(fornecedor), b["nome"])
    linhas = [dict(zip(("mes", "uf", "tipo", "cod_categoria", "categoria", "cod_subcategoria", "subcategoria"), k),
                   itens=a["itens"], compras=len(a["compras"]), valor_estimado=round(a["valor_estimado"], 2))
              for k, a in acc.items()]
    total = sum(x["valor_estimado"] for x in linhas) or 1
    v_sem = sum(v for v, _ in sem_codigo)
    print(f"{ini:%Y-%m}: {n} itens distintos ({stats['recebidos']} recebidos nas 2 passadas, {stats['extras']} só na 2ª) "
          f"-> {len(linhas)} linhas agregadas "
          f"({descartados} valores acima de R$ {VALOR_MAX_ITEM:,.0f} fora da soma; "
          f"{len(sem_codigo)} itens sem categoria = {100 * v_sem / total:.0f}% do valor)", flush=True)
    for v, desc in sorted(sem_codigo, reverse=True)[:3]:
        print(f"    sem categoria: R$ {v:,.0f} | {desc[:80]}", flush=True)
    if acima:
        print(f"    fora da soma (> R$ {VALOR_MAX_ITEM:,.0f}): {len(acima)} itens, "
              f"R$ {sum(v for v, _, _ in acima) / 1e9:,.1f} bi; os maiores:", flush=True)
        for v, pncp, desc in sorted(acima, key=lambda x: -x[0])[:5]:
            print(f"      R$ {v / 1e6:,.0f} mi | {pncp} | {desc[:70]}", flush=True)
    vencedores = top_vencedores(venc, ini.isoformat())
    homologado = sum(b["itens"] for b in venc.values())
    print(f"    vencedores: {homologado} itens homologados, {len({k[2] for k in venc})} fornecedores "
          f"-> {len(vencedores)} linhas (top {TOP_VENCEDORES} por categoria + demais)", flush=True)
    produtos = top_por_produto(venc_pdm, ini.isoformat())
    usados = {x["cnpj"] for x in produtos}
    print(f"    por produto: {len(nome_pdm)} produtos -> {len(produtos)} linhas (top {TOP_POR_PRODUTO} por produto)",
          flush=True)
    return {"compras": linhas, "vencedores": vencedores, "produtos": produtos,
            "dim_produto": [{"cod_pdm": k, "produto": v} for k, v in nome_pdm.items()],
            "dim_fornecedor": [{"cnpj": k, "fornecedor": v} for k, v in nome_forn.items() if k in usados]}


def supabase():
    url = os.environ["SUPABASE_URL"].rstrip("/") + "/rest/v1"
    key = os.environ["SUPABASE_KEY"]
    return url, {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def gravar_catalogo(material, servico):
    """Nomes das categorias numa tabela à parte: repetidos nas ~7 mil linhas/mês, triplicariam o espaço."""
    linhas = ([{"tipo": "M", "cod_subcategoria": c, "subcategoria": limpar(n), "cod_categoria": g,
                "categoria": limpar(gn)} for c, (g, gn, n) in material.items()]
              + [{"tipo": "S", "cod_subcategoria": c, "subcategoria": limpar(n), "cod_categoria": g,
                  "categoria": limpar(gn)} for c, (g, gn, n) in servico.items()])
    url, head = supabase()
    requests.post(f"{url}/dim_catalogo_compras", json=linhas, timeout=120,
                  headers={**head, "Prefer": "resolution=merge-duplicates"}).raise_for_status()


def _substituir_mes(tabela, mes, linhas):
    """Apaga o mês e grava de novo: rodar o mesmo mês outra vez não duplica."""
    url, head = supabase()
    requests.delete(f"{url}/{tabela}", params={"mes": f"eq.{mes}"}, headers=head, timeout=60).raise_for_status()
    for i in range(0, len(linhas), 1000):
        requests.post(f"{url}/{tabela}", json=linhas[i:i + 1000], headers=head, timeout=120).raise_for_status()


def _upsert(tabela, linhas):
    """Insere ou atualiza pela chave primária (nomes de produto e fornecedor)."""
    url, head = supabase()
    for i in range(0, len(linhas), 1000):
        requests.post(f"{url}/{tabela}", json=linhas[i:i + 1000], timeout=120,
                      headers={**head, "Prefer": "resolution=merge-duplicates"}).raise_for_status()


def gravar(mes, r):
    colunas = ("mes", "uf", "tipo", "cod_subcategoria", "itens", "compras", "valor_estimado")
    _substituir_mes("gold_compras_mensal", mes, [{k: x[k] for k in colunas} for x in r["compras"]])
    _substituir_mes("gold_vencedores_mensal", mes, r["vencedores"])
    _upsert("dim_produto_compras", r["dim_produto"])      # nomes antes das linhas que os usam
    _upsert("dim_fornecedor", r["dim_fornecedor"])
    _substituir_mes("gold_vencedores_produto", mes, r["produtos"])


def meses(de, ate):
    a, m = de
    while (a, m) <= ate:
        yield a, m
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)


def ano_mes(s):
    d = datetime.strptime(s, "%Y-%m")
    return d.year, d.month


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    hoje = datetime.now(BRT).date()
    # padrão: os 2 meses anteriores + o atual — o vencedor só aparece no item depois da homologação,
    # semanas depois da publicação, então os meses recentes precisam ser refeitos
    a0, m0 = hoje.year, hoje.month - JANELA_MESES
    inicio = (a0 - 1, m0 + 12) if m0 < 1 else (a0, m0)
    ap = argparse.ArgumentParser()
    ap.add_argument("--de", type=ano_mes, default=inicio, help="AAAA-MM (padrão: 2 meses atrás)")
    ap.add_argument("--ate", type=ano_mes, default=(hoje.year, hoje.month), help="AAAA-MM (padrão: mês atual)")
    ap.add_argument("--dry-run", action="store_true", help="não grava no Supabase; salva CSV")
    ap.add_argument("--csv", default="compras_mensal.csv")
    a = ap.parse_args()

    uf, material, servico = dimensoes()
    if not a.dry_run:
        gravar_catalogo(material, servico)
    acumulado = defaultdict(list)
    for ano, mes in meses(a.de, a.ate):
        r = agregar_mes(ano, mes, uf, material, servico)
        if a.dry_run:
            for k, v in r.items():
                acumulado[k] += v
        else:
            gravar(f"{ano}-{mes:02d}-01", r)  # mês a mês: se cair no meio, o que veio fica
    if a.dry_run:
        sufixo = {"compras": "", "vencedores": "_vencedores", "produtos": "_produtos",
                  "dim_produto": "_dim_produto", "dim_fornecedor": "_dim_fornecedor"}
        for k, dados in acumulado.items():
            nome = a.csv.replace(".csv", sufixo[k] + ".csv")
            if dados:
                with open(nome, "w", newline="", encoding="utf-8-sig") as f:
                    w = csv.DictWriter(f, fieldnames=list(dados[0]))
                    w.writeheader()
                    w.writerows(dados)
                print(f"{len(dados)} linhas em {nome}")
