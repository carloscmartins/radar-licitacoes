"""Coletor PNCP -> Supabase (camada bronze) + alertas no Telegram.

Uso:  python coletor.py --dias 1 --modalidade 6 4 8
      python coletor.py --dry-run          # só consulta o PNCP, não grava nem alerta
Env:  SUPABASE_URL, SUPABASE_KEY (service_role), opcional TELEGRAM_TOKEN, TELEGRAM_CHAT_ID, PALAVRAS
Doc da API: https://pncp.gov.br/api/consulta/swagger-ui/index.html  (confira nomes de parâmetros lá)
Modalidades comuns: 6 = Pregão Eletrônico, 8 = Dispensa, 4 = Concorrência Eletrônica
"""
import argparse, os, re, sys, time, unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import requests

# "atualizacao" filtra por dataAtualizacaoGlobal: traz as novas e as alteradas (suspensão, revogação,
# prorrogação de prazo...). "publicacao" só traria as novas e a bronze ficaria desatualizada.
API = "https://pncp.gov.br/api/consulta/v1/contratacoes/atualizacao"
BRT = ZoneInfo("America/Sao_Paulo")  # o PNCP manda datas em horário de Brasília, sem fuso
RETENCAO_DIAS = 60                   # o plano free do Supabase tem ~500 MB; ver aplicar_retencao no schema.sql


def supabase():
    url = os.environ["SUPABASE_URL"].rstrip("/") + "/rest/v1"
    key = os.environ["SUPABASE_KEY"]
    return url, {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def buscar(data_ini: str, data_fim: str, modalidade: int):
    pagina = 1
    while True:
        # a API pública devolve 5xx/timeout de vez em quando e 429 (sem Retry-After) se formos rápidos
        for tentativa in range(5):
            try:
                r = requests.get(API, params={
                    "dataInicial": data_ini, "dataFinal": data_fim,
                    "codigoModalidadeContratacao": modalidade,
                    "pagina": pagina, "tamanhoPagina": 50,
                }, timeout=60)
                if r.status_code != 429 and r.status_code < 500:
                    break
            except requests.RequestException:
                if tentativa == 4:
                    raise
            time.sleep(15 * 2 ** tentativa)  # 15s, 30s, 60s, 120s, 240s
        if r.status_code == 204:          # sem resultados
            return
        r.raise_for_status()
        corpo = r.json()
        yield from corpo.get("data", [])
        if pagina >= corpo.get("totalPaginas", 1):
            return
        pagina += 1
        time.sleep(1.5)                   # gentileza com a API pública (evita o 429)


def gravar_bronze(registros):
    url, head = supabase()
    head = {**head, "Prefer": "resolution=merge-duplicates"}  # upsert pela PK
    # dedup no lote: o Postgres recusa upsert com a mesma PK duas vezes no mesmo comando
    unicos = {x["numeroControlePNCP"]: x for x in registros}
    linhas = [{"numero_controle_pncp": k, "payload": v} for k, v in unicos.items()]
    for i in range(0, len(linhas), 500):
        r = requests.post(f"{url}/bronze_contratacoes", json=linhas[i:i + 500], headers=head, timeout=60)
        r.raise_for_status()
    return len(linhas)


def ja_alertados(ids):
    url, head = supabase()
    vistos = set()
    ids = list(ids)
    for i in range(0, len(ids), 100):     # lotes para não estourar o tamanho da URL
        lista = ",".join(f'"{x}"' for x in ids[i:i + 100])
        r = requests.get(f"{url}/alertas_enviados", headers=head, timeout=30,
                         params={"select": "numero_controle_pncp", "numero_controle_pncp": f"in.({lista})"})
        r.raise_for_status()
        vistos.update(x["numero_controle_pncp"] for x in r.json())
    return vistos


def marcar_alertado(id_pncp):
    url, head = supabase()
    r = requests.post(f"{url}/alertas_enviados", json={"numero_controle_pncp": id_pncp},
                      headers={**head, "Prefer": "resolution=ignore-duplicates"}, timeout=30)
    r.raise_for_status()


def mensagem(x):
    orgao = x.get("orgaoEntidade") or {}
    valor = x.get("valorTotalEstimado")
    valor = f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if valor else "n/d"
    return (f"🔔 {x.get('modalidadeNome')} — {orgao.get('razaoSocial')}\n"
            f"{(x.get('objetoCompra') or '')[:300]}\n"
            f"Valor estimado: {valor}\n"
            f"Encerra: {(x.get('dataEncerramentoProposta') or 'n/d')[:16].replace('T', ' ')}\n"
            f"https://pncp.gov.br/app/editais/{orgao.get('cnpj')}/{x.get('anoCompra')}/{x.get('sequencialCompra')}")


def prazo_aberto(x, agora):
    fim = x.get("dataEncerramentoProposta")
    return bool(fim) and datetime.fromisoformat(fim).replace(tzinfo=BRT) > agora


def expirado(x, agora, dias=RETENCAO_DIAS):
    """Mesmo critério da função aplicar_retencao no schema.sql: encerramento (ou publicação) > `dias` atrás."""
    ref = x.get("dataEncerramentoProposta") or x.get("dataPublicacaoPncp")
    return bool(ref) and datetime.fromisoformat(ref).replace(tzinfo=BRT) < agora - timedelta(days=dias)


def aplicar_retencao(dias=RETENCAO_DIAS):
    url, head = supabase()
    r = requests.post(f"{url}/rpc/aplicar_retencao", json={"dias": dias}, headers=head, timeout=120)
    r.raise_for_status()
    return r.json()


def normalizar(texto):
    """Minúsculas e sem acento: editais escrevem "ANÁLISE", "analise", "Análise"..."""
    t = unicodedata.normalize("NFKD", (texto or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def padrao_palavras(env=None):
    """PALAVRAS (separadas por vírgula) -> regex de palavra inteira, sem acento.
    Palavra inteira evita falso positivo: "dados" não casa com "cuidados". None se não houver palavras."""
    palavras = [normalizar(p).strip() for p in (env if env is not None else os.getenv("PALAVRAS", "")).split(",")]
    # cada palavra aceita plural com "s" ("softwares", "licencas de uso"); espaços múltiplos também
    termos = [r"\s+".join(re.escape(w) + "s?" for w in p.split()) for p in palavras if p]
    return re.compile(r"\b(?:" + "|".join(termos) + r")\b") if termos else None


def filtrar(registros, padrao):
    """Bate palavra-chave no objeto e só mantém o que ainda aceita proposta."""
    if padrao is None:
        return []
    agora = datetime.now(BRT)
    return [x for x in registros
            if prazo_aberto(x, agora) and padrao.search(normalizar(x.get("objetoCompra")))]


def alertar(registros):
    token, chat = os.getenv("TELEGRAM_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    padrao = padrao_palavras()
    if not (token and chat and padrao):
        print("alertas desligados (faltam TELEGRAM_TOKEN, TELEGRAM_CHAT_ID ou PALAVRAS)")
        return 0
    candidatos = {x["numeroControlePNCP"]: x for x in filtrar(registros, padrao)}
    novos = [x for k, x in candidatos.items() if k not in ja_alertados(candidatos)]
    enviados = 0
    for x in novos:
        r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          json={"chat_id": chat, "text": mensagem(x)}, timeout=30)
        if r.ok:
            marcar_alertado(x["numeroControlePNCP"])
            enviados += 1
        else:
            print(f"falha no Telegram ({r.status_code}): {r.text[:200]}", file=sys.stderr)
        time.sleep(1)                     # limite do Telegram: ~1 msg/s por chat
    return enviados


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # console do Windows não imprime emoji em cp1252
    ap = argparse.ArgumentParser()
    ap.add_argument("--dias", type=int, default=1)
    ap.add_argument("--modalidade", type=int, nargs="+", default=[6, 4, 8])
    ap.add_argument("--dry-run", action="store_true", help="só consulta o PNCP e mostra o que alertaria")
    a = ap.parse_args()
    fim = datetime.now(BRT).date()
    ini = fim - timedelta(days=a.dias)
    regs = []
    for m in a.modalidade:
        lote = list(buscar(ini.strftime("%Y%m%d"), fim.strftime("%Y%m%d"), m))
        print(f"modalidade {m}: {len(lote)} contratações")
        regs += lote
        time.sleep(1.5)
    # contratações antigas que só tiveram uma atualização: não regravar o que a retenção já apagou
    agora = datetime.now(BRT)
    antigas = sum(expirado(x, agora) for x in regs)
    regs = [x for x in regs if not expirado(x, agora)]
    print(f"{antigas} ignoradas por já estarem fora da retenção de {RETENCAO_DIAS} dias")
    if a.dry_run:
        for x in filtrar(regs, padrao_palavras()):
            print("---\n" + mensagem(x))
        sys.exit(0)
    if regs:
        print(f"{gravar_bronze(regs)} gravadas na bronze")
        print(f"{alertar(regs)} alertas enviados")
    print(f"{aplicar_retencao()} contratações expiradas removidas da bronze")
