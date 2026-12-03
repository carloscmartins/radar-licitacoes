"""Radar de Licitações — interface de análise (Streamlit).

Lê as views silver/gold do Supabase com um usuário SOMENTE LEITURA.
Env: DATABASE_URL=postgresql://radar_leitura.<ref>:<senha>@<host-pooler>:5432/postgres
     DATABASE_URL_RAG, OPENROUTER_API_KEY (aba "Pergunte ao edital", ver rag.py)
"""
import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import create_engine, text

BRT = ZoneInfo("America/Sao_Paulo")  # o container roda em UTC; "hoje" é o de Brasília


def normalizar(serie: pd.Series) -> pd.Series:
    """Minúsculas e sem acento (mesma ideia do coletor): "minerio" acha "MINÉRIO"."""
    return (serie.fillna("").str.lower().str.normalize("NFKD")
            .str.encode("ascii", "ignore").str.decode("ascii"))


st.set_page_config(page_title="Radar de Licitações", page_icon="📡", layout="wide")


@st.cache_resource
def engine():
    return create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True, pool_size=2)


@st.cache_data(ttl=600)  # recarrega do banco a cada 10 min
def carregar(desde: date) -> pd.DataFrame:
    sql = text("""
        select numero_controle_pncp, orgao_cnpj, orgao_nome, uf, municipio, modalidade,
               objeto, valor_estimado, ano_compra, sequencial_compra,
               data_publicacao, data_encerramento, situacao
        from silver_contratacoes
        -- publicadas no período OU ainda abertas: a carga inicial trouxe licitações abertas
        -- publicadas há meses, que um filtro só por publicação esconderia
        where data_publicacao >= :desde or data_encerramento > now()
    """)
    with engine().connect() as c:
        df = pd.read_sql(sql, c, params={"desde": desde})
    df["link"] = ("https://pncp.gov.br/app/editais/" + df["orgao_cnpj"].astype(str) + "/"
                  + df["ano_compra"].astype(str) + "/" + df["sequencial_compra"].astype(str))
    df["objeto_busca"] = normalizar(df["objeto"])  # calculado uma vez por carga, não a cada filtro
    return df


def brl(v) -> str:
    return f"R$ {v:,.0f}".replace(",", "X").replace(".", ",").replace("X", ".")


# ---------------- Filtros ----------------
st.sidebar.title("📡 Radar")
dias = st.sidebar.slider("Período de publicação (dias)", 1, 90, 30,
                         help="Licitações com proposta ainda aberta aparecem sempre, mesmo se publicadas antes.")
try:
    df = carregar(datetime.now(BRT).date() - timedelta(days=dias))
except Exception as e:  # mostra erro de conexão de forma legível
    st.error(f"Não consegui ler o banco: {e}")
    st.stop()

if df.empty:
    st.info("Nenhuma licitação no período. A coleta já rodou?")
    st.stop()

ufs = st.sidebar.multiselect("UF", sorted(df["uf"].dropna().unique()))
mods = st.sidebar.multiselect("Modalidade", sorted(df["modalidade"].dropna().unique()))
busca = st.sidebar.text_input("Palavra no objeto", placeholder="ex.: software, minério",
                              help="Não diferencia maiúsculas nem acentos.")
so_abertas = st.sidebar.checkbox("Só com proposta aberta", value=True)

f = df.copy()
if ufs:
    f = f[f["uf"].isin(ufs)]
if mods:
    f = f[f["modalidade"].isin(mods)]
if busca.strip():
    termo = normalizar(pd.Series([busca.strip()])).iloc[0]
    f = f[f["objeto_busca"].str.contains(termo, regex=False)]
if so_abertas:
    agora = pd.Timestamp.now(tz="UTC")
    f = f[pd.to_datetime(f["data_encerramento"], utc=True) > agora]

aba_painel, aba_lista, aba_rag = st.tabs(["📊 Painel", "📋 Licitações", "💬 Pergunte ao edital"])

# ---------------- Painel ----------------
with aba_painel:
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Licitações", f"{len(f):,}".replace(",", "."))
    c2.metric("Valor estimado total", brl(f["valor_estimado"].sum()))
    c3.metric("Ticket médio", brl(f["valor_estimado"].mean()) if f["valor_estimado"].notna().any() else "—")
    c4.metric("Órgãos distintos", f["orgao_cnpj"].nunique())

    semana = (f.assign(semana=pd.to_datetime(f["data_publicacao"], utc=True)
                                   .dt.tz_convert(BRT).dt.tz_localize(None).dt.to_period("W").dt.start_time)
               .groupby("semana", as_index=False).agg(qtd=("numero_controle_pncp", "count"),
                                                       valor=("valor_estimado", "sum")))
    st.plotly_chart(px.bar(semana, x="semana", y="qtd", title="Publicações por semana"),
                    use_container_width=True)

    col_a, col_b = st.columns(2)
    por_uf = f.groupby("uf", as_index=False)["valor_estimado"].sum().nlargest(15, "valor_estimado")
    col_a.plotly_chart(px.bar(por_uf, x="valor_estimado", y="uf", orientation="h",
                              title="Valor estimado por UF (top 15)"), use_container_width=True)
    top_org = f.groupby("orgao_nome", as_index=False)["valor_estimado"].sum().nlargest(10, "valor_estimado")
    col_b.plotly_chart(px.bar(top_org, x="valor_estimado", y="orgao_nome", orientation="h",
                              title="Órgãos que mais compram (top 10)"), use_container_width=True)

# ---------------- Lista ----------------
with aba_lista:
    cols = ["data_publicacao", "data_encerramento", "uf", "municipio", "orgao_nome",
            "modalidade", "objeto", "valor_estimado", "link"]
    st.dataframe(
        f[cols].sort_values("data_publicacao", ascending=False),
        use_container_width=True, hide_index=True,
        column_config={
            "link": st.column_config.LinkColumn("PNCP", display_text="abrir"),
            "valor_estimado": st.column_config.NumberColumn("Valor (R$)", format="%.2f"),
            "objeto": st.column_config.TextColumn("Objeto", width="large"),
        },
    )
    st.download_button("⬇️ Baixar CSV", f[cols].to_csv(index=False).encode("utf-8-sig"),
                       "licitacoes.csv", "text/csv")

# ---------------- RAG: pergunte ao edital ----------------
@st.cache_resource(show_spinner="Carregando o modelo de leitura (só na primeira vez)…")
def embeddings():
    import rag
    return rag.Embeddings()


def _rotulo(r) -> str:
    enc = pd.to_datetime(r["data_encerramento"], utc=True)
    quando = enc.tz_convert(BRT).strftime("%d/%m") if pd.notna(enc) else "--/--"
    return f"{quando} · {r['uf'] or '??'} · {r['modalidade']} · {(r['objeto'] or '')[:90]}"


def _fonte(t) -> str:
    return f"{t['documento']}" + (f", p. {t['pagina']}" if t["pagina"] else "")


with aba_rag:
    if not os.getenv("DATABASE_URL_RAG"):
        st.info("A leitura de editais não está configurada neste servidor (falta `DATABASE_URL_RAG`; "
                "ver app/DEPLOY.md).")
    elif f.empty:
        st.info("Nenhuma licitação com os filtros atuais. Ajuste os filtros na barra lateral.")
    else:
        import rag
        from contextlib import closing

        st.caption("Escolha uma licitação da lista filtrada na barra lateral. Na primeira pergunta o radar "
                   "baixa o Edital e o Termo de Referência do PNCP e lê o texto; as respostas citam documento "
                   "e página. **Confira sempre no edital antes de decidir.**")
        opcoes = f.sort_values("data_encerramento", na_position="last").head(300)
        numero = st.selectbox("Licitação (encerramento · UF · modalidade · objeto)", opcoes["numero_controle_pncp"],
                              format_func=lambda n: _rotulo(opcoes.loc[opcoes["numero_controle_pncp"] == n].iloc[0]))
        linha = opcoes.loc[opcoes["numero_controle_pncp"] == numero].iloc[0]
        contratacao = {**linha.to_dict(), "ano_compra": int(linha["ano_compra"]),
                       "sequencial_compra": int(linha["sequencial_compra"])}
        st.markdown(f"**{linha['orgao_nome']}** ({linha['municipio']}/{linha['uf']}) · "
                    f"[abrir no PNCP]({linha['link']})  \n{linha['objeto']}")

        try:
            with closing(rag.conectar()) as conn:
                situacao = rag.status(conn, numero)
        except Exception as e:
            st.error(f"Não consegui acessar a base de editais: {e}")
            st.stop()

        if situacao is None or situacao["status"] == "erro":
            if situacao is not None:
                st.warning(f"A última leitura falhou: {situacao['detalhe']}")
            if st.button("📖 Ler o edital (30 a 90 segundos)", type="primary"):
                with st.status("Lendo o edital…", expanded=True) as caixa:
                    try:
                        with closing(rag.conectar()) as conn:
                            situacao = rag.indexar(conn, contratacao, embeddings(), progresso=caixa.write)
                        caixa.update(label="Leitura concluída", state="complete", expanded=False)
                    except Exception as e:
                        caixa.update(label=f"Falhou: {e}", state="error")
                        st.stop()
                st.rerun()
        elif situacao["status"] in ("sem_texto", "sem_documentos"):
            st.warning(f"Não dá para responder sobre este edital: {situacao['detalhe']}.")
            if st.button("Tentar ler de novo"):
                with st.spinner("Lendo de novo…"), closing(rag.conectar()) as conn:
                    rag.indexar(conn, contratacao, embeddings(), progresso=lambda _: None)
                st.rerun()
        else:
            docs = ", ".join(f"{d['tipo']} ({d.get('paginas', '?')} págs)" for d in situacao["documentos"] or [])
            st.caption(f"✅ Lido em {pd.Timestamp(situacao['indexado_em']).tz_convert(BRT):%d/%m %H:%M}: "
                       f"{docs} · {situacao['n_trechos']} trechos")

            conversa = st.session_state.setdefault("conversas", {}).setdefault(numero, [])
            for msg in conversa:
                with st.chat_message(msg["papel"]):
                    st.markdown(msg["texto"])
                    if msg.get("trechos"):
                        with st.expander("Trechos do edital usados"):
                            for t in msg["trechos"]:
                                st.markdown(f"**{_fonte(t)}**\n\n> {t['trecho'][:700]}")

            pergunta = st.chat_input("Pergunte ao edital: prazo de entrega? exige atestado? validade da proposta?")
            if pergunta:
                conversa.append({"papel": "user", "texto": pergunta})
                with st.spinner("Procurando no edital…"):
                    with closing(rag.conectar()) as conn:
                        trechos = [dict(t) for t in rag.buscar(conn, numero, pergunta, embeddings())]
                    try:
                        resposta, modelo = rag.responder(pergunta, trechos, contratacao)
                        if resposta is None:
                            resposta = ("_Modelo de IA não configurado (`OPENROUTER_API_KEY`): "
                                        "abaixo, os trechos do edital mais ligados à pergunta._")
                        else:
                            resposta += f"\n\n<sub>modelo: {modelo}</sub>"
                    except Exception as e:
                        resposta = f"_O modelo de IA não respondeu ({e}). Abaixo, os trechos mais ligados à pergunta._"
                conversa.append({"papel": "assistant", "texto": resposta, "trechos": trechos})
                st.rerun()
