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

aba_painel, aba_lista, aba_rag, aba_mercado, aba_vender = st.tabs(
    ["📊 Painel", "📋 Licitações", "💬 Pergunte ao edital", "📈 O que o governo compra", "🤝 Para quem vender"])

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

# ---------------- Mercado: o que o governo compra (Compras.gov.br) ----------------
# Fica ANTES do RAG no script: o RAG usa st.stop() em erro, o que cortaria esta aba.
REGIAO = {**dict.fromkeys(["AC", "AM", "AP", "PA", "RO", "RR", "TO"], "Norte"),
          **dict.fromkeys(["AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"], "Nordeste"),
          **dict.fromkeys(["DF", "GO", "MS", "MT"], "Centro-Oeste"),
          **dict.fromkeys(["ES", "MG", "RJ", "SP"], "Sudeste"),
          **dict.fromkeys(["PR", "RS", "SC"], "Sul")}
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
AZUL = "#257de0"                                     # série única: uma cor só, sem legenda
ANOS_CORES = ["#257de0", "#f47230", "#00b894"]       # 3 primeiros slots categóricos (validados juntos)
RAMPA_AZUL = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
SEM_CATEGORIA = "Sem categoria no catálogo"
MEDIDAS = {"Valor estimado (R$)": "valor_estimado", "Itens": "itens",
           "Licitações com o item": "compras"}


@st.cache_data(ttl=3600)  # o coletor do Compras.gov.br roda no máximo 1x por dia
def carregar_mercado() -> pd.DataFrame:
    with engine().connect() as c:
        m = pd.read_sql(text("select * from gold_compras_categoria"), c)
    m["mes"] = pd.to_datetime(m["mes"])
    m["regiao"] = m["uf"].map(REGIAO).fillna("Sem UF")
    m["categoria"] = m["categoria"].fillna(SEM_CATEGORIA)
    m["subcategoria"] = m["subcategoria"].fillna("Sem classificação")
    return m


def _fmt(v, coluna) -> str:
    return brl(v) if coluna.startswith("valor") else f"{v:,.0f}".replace(",", ".")


DEMAIS = "DEMAIS"   # linha que soma os fornecedores fora do top 30 do mês (ver coletor_compras.py)


@st.cache_data(ttl=3600)
def carregar_vencedores() -> pd.DataFrame | None:
    """Vencedores por mês × categoria. None se a tabela ainda não existe (schema/policy não aplicados)."""
    try:
        with engine().connect() as c:
            v = pd.read_sql(text("select * from gold_vencedores_categoria"), c)
    except Exception:
        return None
    v["mes"] = pd.to_datetime(v["mes"])
    v["categoria"] = v["categoria"].fillna(SEM_CATEGORIA)
    return v


@st.cache_data(ttl=86400, show_spinner=False)  # cadastro muda pouco: 1 dia de cache por CNPJ
def fornecedor_detalhes(cnpj: str) -> dict | None:
    return _sicaf(cnpj)


def _sicaf(cnpj: str) -> dict | None:
    """Cadastro do fornecedor no SICAF (API de dados abertos do Compras.gov.br), consultado na hora do
    clique, sem guardar no Supabase. None se não encontrar. `ativo` é obrigatório na API.
    Sem cache do Streamlit: também é chamada em threads (localização de vários fornecedores de uma vez)."""
    import requests
    url = "https://dadosabertos.compras.gov.br/modulo-fornecedor/1_consultarFornecedor"
    for ativo in ("true", "false"):
        r = requests.get(url, params={"pagina": 1, "tamanhoPagina": 10, "cnpj": cnpj, "ativo": ativo}, timeout=30)
        r.raise_for_status()
        if r.json().get("resultado"):
            return r.json()["resultado"][0]
    return None


def mostrar_fornecedor(cnpj: str):
    try:
        f = fornecedor_detalhes(cnpj)
    except Exception as e:
        st.warning(f"Não consegui consultar o cadastro agora ({type(e).__name__}). Tente de novo em instantes.")
        return
    if not f:
        st.info("Fornecedor não encontrado no cadastro do SICAF.")
        return
    st.markdown(f"#### {f.get('nomeRazaoSocialFornecedor')}"
                + (f"  \n_{f['nomeFantasia']}_" if f.get("nomeFantasia") else ""))
    d1, d2, d3 = st.columns(3)
    d1.metric("Porte", f.get("porteEmpresaNome") or "—")
    d2.metric("Local", f"{f.get('nomeMunicipio') or '—'}/{f.get('ufSigla') or '—'}")
    d3.metric("Cadastro", ("ativo" if f.get("ativo") else "inativo")
              + (" · habilitado" if f.get("statusHabilitacaoGeral") == "Sim" else ""),
              help="Situação no SICAF; 'habilitado' = documentação de habilitação em dia.")
    st.markdown(f"**Atividade principal (CNAE {f.get('codigoCnae') or '—'}):** {f.get('nomeCnae') or '—'}  \n"
                f"**Natureza jurídica:** {f.get('naturezaJuridicaNome') or '—'}  \n"
                f"**Contato comercial:** {f.get('email') or '—'} · {f.get('telefone') or '—'}  \n"
                f"**Sócios/responsáveis:** {len(f.get('socios') or [])} (nomes mascarados na própria fonte)")
    linhas = f.get("linhasFornecimento") or []
    if linhas:
        with st.expander(f"Linhas de fornecimento cadastradas ({len(linhas)})"):
            for l in linhas:
                cod = l.get("codigoCatmat") or l.get("codigoCatser") or ""
                st.markdown(f"- `{cod}` {' '.join((l.get('descricao') or '').split()).capitalize()}")
    st.caption(f"Fonte: SICAF / dados abertos do Compras.gov.br. Mais detalhes no "
               f"[Portal da Transparência](https://portaldatransparencia.gov.br/pessoa-juridica/{cnpj}).")


def _doc(cnpj: str) -> str:
    """CNPJ formatado; CPF (pessoa física) mascarado: é dado pessoal mesmo sendo público."""
    d = "".join(ch for ch in str(cnpj) if ch.isdigit())
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    if len(d) == 11:
        return f"***.{d[3:6]}.{d[6:9]}-**"
    return str(cnpj)


def _barras(dados, eixo, coluna, rotulo, titulo, altura=None):
    """Barras horizontais de série única, maior em cima, valor formatado no hover."""
    dados = dados.sort_values(coluna)
    # nomes do catálogo chegam a 100+ caracteres e espremem as barras: corta no eixo, inteiro no hover
    curto = [n if len(n) <= 45 else n[:44] + "…" for n in dados[eixo]]
    fig = px.bar(dados, x=coluna, y=curto, orientation="h", title=titulo,
                 color_discrete_sequence=[AZUL], height=altura or max(260, 28 * len(dados) + 90))
    fig.update_traces(customdata=list(zip(dados[eixo], [_fmt(v, coluna) for v in dados[coluna]])),
                      hovertemplate="%{customdata[0]}<br>" + rotulo + ": %{customdata[1]}<extra></extra>")
    fig.update_layout(xaxis_title=rotulo, yaxis_title=None, margin=dict(l=0, r=10, t=40, b=0))
    return fig


with aba_mercado:
    try:
        mercado = carregar_mercado()
        if mercado.empty:  # tabela criada, carga histórica ainda não gravou nenhum mês
            st.info("A coleta dos dados de mercado (Compras.gov.br) ainda está em andamento. "
                    "Volte em algumas horas.")
    except Exception as e:  # tabela ainda não criada (schema.sql) ou sem policy para o radar_leitura
        mercado = pd.DataFrame()
        st.info(f"Os dados de mercado ainda não estão disponíveis ({type(e).__name__}). "
                "Rode o schema.sql, a policy do passo 1c do DEPLOY.md e o coletor_compras.py.")
    if not mercado.empty:
        st.caption("Itens das licitações (Lei 14.133) que passaram pelo **Compras.gov.br**: governo federal e "
                   "estados e municípios que usam o sistema — não é o Brasil inteiro. Valores são **estimados** "
                   "no edital, não o que foi pago. Categorias do catálogo oficial (CATMAT/CATSER).")
        meses_disp = sorted(mercado["mes"].dt.strftime("%Y-%m").unique())   # "AAAA-MM"
        c1, c2, c3, c4 = st.columns([3, 2, 2, 2])
        de, ate = c1.select_slider("Período", options=meses_disp, value=(meses_disp[0], meses_disp[-1]),
                                   format_func=lambda s: f"{MESES[int(s[5:]) - 1]}/{s[:4]}")
        de, ate = pd.Timestamp(de + "-01").date(), pd.Timestamp(ate + "-01").date()
        regioes = c2.multiselect("Região", ["Norte", "Nordeste", "Centro-Oeste", "Sudeste", "Sul"])
        tipo = c3.radio("Tipo", ["Tudo", "Material", "Serviço"], horizontal=True)
        # abre em "Itens": a contagem não é distorcida por valor estimado digitado errado (ver VALOR_MAX_ITEM
        # no coletor); o valor fica a um clique
        rotulo = c4.radio("Medir por", list(MEDIDAS), index=1,
                          help="Valor estimado tem erros de cadastro na origem (itens acima de R$ 100 mi ficam fora "
                               "da soma). 'Licitações com o item' conta em quantas licitações a categoria aparece.")
        col = MEDIDAS[rotulo]

        m = mercado[(mercado["mes"].dt.date >= de) & (mercado["mes"].dt.date <= ate)]
        if regioes:
            m = m[m["regiao"].isin(regioes)]
        if tipo != "Tudo":
            m = m[m["tipo"] == tipo[0]]

        k1, k2, k3 = st.columns(3)
        k1.metric("Valor estimado", brl(m["valor_estimado"].sum()))
        k2.metric("Itens", _fmt(m["itens"].sum(), "itens"))
        k3.metric("Categorias com compra", m.loc[m["categoria"] != SEM_CATEGORIA, "categoria"].nunique())

        # --- O quê
        st.subheader("O que mais compra")
        # Itens sem código do catálogo (o órgão não classificou): em 2024 eram a maior parte do VALOR (obras,
        # locação de veículos, engenharia), em 2025 ~10% e em 2026 ~0%. Não há como recuperar a categoria
        # pela API: ficam fora do ranking, com aviso de quanto pesam no período.
        sem = m[m["categoria"] == SEM_CATEGORIA]
        pct_sem = 100 * sem[col].sum() / m[col].sum() if m[col].sum() else 0
        if pct_sem >= 5:
            st.warning(f"**{pct_sem:.0f}%** ({rotulo.lower()}) do período está em itens **sem categoria no "
                       "catálogo**: o órgão não classificou o item (comum até 2024, sobretudo obras e serviços "
                       "grandes). Eles ficam fora do ranking abaixo, mas entram em região e sazonalidade.")
        por_cat = (m[m["categoria"] != SEM_CATEGORIA]
                   .groupby("categoria", as_index=False)[col].sum().nlargest(15, col))
        st.plotly_chart(_barras(por_cat, "categoria", col, rotulo, f"Top 15 categorias — {rotulo}"),
                        use_container_width=True)
        escolha = st.selectbox("Detalhar uma categoria (também filtra a sazonalidade abaixo)",
                               ["Todas"] + por_cat.sort_values(col, ascending=False)["categoria"].tolist())
        foco = m if escolha == "Todas" else m[m["categoria"] == escolha]
        if escolha != "Todas":
            por_sub = foco.groupby("subcategoria", as_index=False)[col].sum().nlargest(15, col)
            st.plotly_chart(_barras(por_sub, "subcategoria", col, rotulo, f"{escolha}: o que mais compra dentro dela"),
                            use_container_width=True)

        # --- Quem vende (itens homologados: o próprio item traz o fornecedor vencedor)
        venc = carregar_vencedores()
        if venc is not None and not venc.empty:
            st.subheader("Quem mais vende" + ("" if escolha == "Todas" else f" — {escolha}"))
            v = venc[(venc["mes"].dt.date >= de) & (venc["mes"].dt.date <= ate)]
            if tipo != "Tudo":
                v = v[v["tipo"] == tipo[0]]
            if escolha != "Todas":
                v = v[v["categoria"] == escolha]
            total_h = v["valor_homologado"].sum()
            todos = (v[v["cnpj"] != DEMAIS]
                     .groupby("cnpj", as_index=False)
                     .agg(fornecedor=("fornecedor", "first"), itens=("itens", "sum"),
                          licitacoes=("compras", "sum"), valor_homologado=("valor_homologado", "sum")))
            # valor mostra os contratos grandes; itens ganhos mostra quem vende com frequência
            ordem = st.radio("Ordenar fornecedores por", ["Valor homologado", "Itens ganhos"], horizontal=True)
            col_ordem = "valor_homologado" if ordem == "Valor homologado" else "itens"
            forn = todos.nlargest(10, col_ordem)
            if total_h > 0 and not forn.empty:
                forn["documento"] = forn["cnpj"].map(_doc)
                # nome + documento no eixo: dois fornecedores com o mesmo nome não viram uma barra só
                forn["rotulo"] = [f"{(f or '?')[:34]} · {d[-8:]}" for f, d in zip(forn["fornecedor"], forn["documento"])]
                top3 = 100 * todos["valor_homologado"].nlargest(3).sum() / total_h   # concentração é sempre por valor
                h1, h2, h3 = st.columns(3)
                h1.metric("Valor homologado", brl(total_h))
                h2.metric("Os 3 maiores ficam com", f"{top3:.0f}%",
                          help="Acima de ~50%: mercado concentrado em poucas empresas.")
                n_forn = int(v.loc[v["cnpj"] != DEMAIS, "cnpj"].nunique() + v.loc[v["cnpj"] == DEMAIS, "fornecedores"].sum())
                h3.metric("Fornecedores (aprox.)", f"{n_forn:,}".replace(",", "."),
                          help="Soma por mês: quem vendeu em vários meses conta mais de uma vez entre os 'demais'.")
                st.plotly_chart(_barras(forn, "rotulo", col_ordem, ordem + (" (R$)" if col_ordem != "itens" else ""),
                                        f"Top 10 fornecedores por {ordem.lower()}"), use_container_width=True)
                st.dataframe(
                    forn[["documento", "fornecedor", "itens", "licitacoes", "valor_homologado"]],
                    use_container_width=True, hide_index=True,
                    column_config={"documento": "CNPJ", "fornecedor": "Fornecedor", "itens": "Itens ganhos",
                                   "licitacoes": "Licitações",
                                   "valor_homologado": st.column_config.NumberColumn("Valor homologado (R$)", format="%.2f")})
                st.caption("Valor **homologado** (resultado da licitação), só de itens já homologados: os meses "
                           "recentes ficam incompletos. Sem recorte por região. Guardamos os 30 maiores fornecedores "
                           "de cada categoria por mês; os demais entram no total, mas não no ranking."
                           + (" O filtro de região não se aplica a esta parte." if regioes else ""))

                # detalhes do fornecedor: consulta o SICAF na hora (CPF fica de fora: dado pessoal)
                so_cnpj = forn[forn["cnpj"].str.fullmatch(r"\d{14}")]
                if not so_cnpj.empty:
                    por_rotulo = {f"{(n or '?')[:60]} · {_doc(c)}": c
                                  for c, n in zip(so_cnpj["cnpj"], so_cnpj["fornecedor"])}
                    s1, s2 = st.columns([4, 1])
                    alvo = por_rotulo[s1.selectbox("Fornecedor", list(por_rotulo), label_visibility="collapsed")]
                    if s2.button("🔎 Ver detalhes", use_container_width=True):
                        st.session_state["fornecedor_aberto"] = alvo
                    aberto = st.session_state.get("fornecedor_aberto")
                    if aberto and aberto == alvo:        # some quando troca o fornecedor na lista
                        with st.container(border=True), st.spinner("Consultando o cadastro (SICAF)…"):
                            mostrar_fornecedor(aberto)
            else:
                st.caption("Ainda sem itens homologados para este recorte.")

        # --- Onde
        st.subheader("Onde compra" + ("" if escolha == "Todas" else f" — {escolha}"))
        g1, g2 = st.columns([1, 2])
        # "Sem UF" (UASG fora do cadastro) é residual e virava uma barra vazia no gráfico
        por_reg = foco[foco["regiao"] != "Sem UF"].groupby("regiao", as_index=False)[col].sum()
        g1.plotly_chart(_barras(por_reg, "regiao", col, rotulo, "Por região", altura=320),
                        use_container_width=True)
        por_uf = foco.dropna(subset=["uf"]).groupby("uf", as_index=False)[col].sum().nlargest(15, col)
        g2.plotly_chart(_barras(por_uf, "uf", col, rotulo, "Por UF (top 15)", altura=320),
                        use_container_width=True)
        st.caption("Brasília (DF) concentra órgãos federais: muita compra nacional aparece como DF.")

        # --- Quando
        st.subheader("Quando compra (sazonalidade)" + ("" if escolha == "Todas" else f" — {escolha}"))
        hoje = datetime.now(BRT).date()
        corrente = pd.Timestamp(hoje.year, hoje.month, 1)   # mês corrente ainda está incompleto
        mensal = foco[foco["mes"] < corrente].groupby("mes", as_index=False)[col].sum()
        mensal["ano"] = mensal["mes"].dt.year.astype(str)
        mensal["n_mes"] = mensal["mes"].dt.month
        mensal["mês"] = mensal["n_mes"].map(lambda i: MESES[i - 1])
        anos = sorted(mensal["ano"].unique())[-3:]  # até 3 anos: cores validadas juntas
        mensal = mensal[mensal["ano"].isin(anos)]
        fig = px.line(mensal, x="n_mes", y=col, color="ano", markers=True, custom_data=["mês"],
                      category_orders={"ano": anos}, color_discrete_sequence=ANOS_CORES[:len(anos)],
                      title=f"{rotulo} por mês, um traço por ano")
        fig.update_traces(line_width=2, marker_size=8,
                          hovertemplate="%{customdata[0]}/%{fullData.name}<br>" + rotulo
                                        + ": %{y:,.0f}<extra></extra>")
        # eixo numérico 1-12: jan a dez sempre visíveis, mesmo com meses sem dado; y a partir de zero
        fig.update_xaxes(tickvals=list(range(1, 13)), ticktext=MESES, range=[0.5, 12.5], title=None)
        fig.update_yaxes(rangemode="tozero", title=rotulo)
        fig.update_layout(legend_title=None, margin=dict(l=0, r=10, t=40, b=0))
        st.plotly_chart(fig, use_container_width=True)
        st.caption(f"Mês de publicação do item no PNCP. {MESES[hoje.month - 1]}/{hoje.year} fica de fora "
                   "por estar incompleto.")

        # Mapa de calor: em que mês cada categoria concentra as compras (% do total do ano da categoria),
        # para comparar o "quando" entre categorias de tamanhos muito diferentes.
        base = m[m["mes"] < corrente]
        top = base[base["categoria"] != SEM_CATEGORIA].groupby("categoria")[col].sum().nlargest(12).index
        calor = (base[base["categoria"].isin(top)]
                 .assign(mês=lambda d: d["mes"].dt.month)
                 .groupby(["categoria", "mês"])[col].sum().unstack(fill_value=0)
                 .reindex(columns=range(1, 13), fill_value=0))
        if not calor.empty:
            calor = calor.div(calor.sum(axis=1), axis=0) * 100
            calor = calor.loc[top]
            fig = px.imshow(calor.values, x=MESES, y=[c[:45] for c in calor.index], aspect="auto",
                            color_continuous_scale=RAMPA_AZUL, labels=dict(color="% do ano"),
                            title="Em que mês cada categoria concentra as compras (% do total da categoria)")
            fig.update_traces(hovertemplate="%{y}<br>%{x}: %{z:.1f}% do ano<extra></extra>", xgap=2, ygap=2)
            fig.update_layout(margin=dict(l=0, r=10, t=40, b=0), height=90 + 30 * len(calor))
            st.plotly_chart(fig, use_container_width=True)
            st.caption("Cada linha soma 100%. Com menos de um ano no período, os meses sem dado ficam claros.")

        with st.expander("Ver tabela"):
            tabela = (foco.groupby(["categoria", "subcategoria"], as_index=False)
                      [["itens", "compras", "valor_estimado"]].sum().sort_values(col, ascending=False))
            st.dataframe(tabela, use_container_width=True, hide_index=True,
                         column_config={"valor_estimado": st.column_config.NumberColumn("Valor (R$)", format="%.2f")})
            st.download_button("⬇️ Baixar CSV", tabela.to_csv(index=False).encode("utf-8-sig"),
                               "mercado.csv", "text/csv")

# ---------------- Para quem vender: quem ganha contratos dos produtos que usam o que eu vendo ----------------
# Fica ANTES do RAG no script (o RAG usa st.stop() em erro).
@st.cache_data(ttl=3600)
def carregar_produtos() -> pd.DataFrame | None:
    """Produtos do catálogo (PDM) que já tiveram vencedor. None se a tabela ainda não existe."""
    try:
        with engine().connect() as c:
            p = pd.read_sql(text("select cod_pdm, produto from dim_produto_compras"), c)
    except Exception:
        return None
    p["busca"] = normalizar(p["produto"])
    return p


@st.cache_data(ttl=3600)
def vencedores_produtos(cods: tuple, desde: date) -> pd.DataFrame:
    """Linhas de gold_vencedores_produto dos produtos escolhidos no período, com nomes."""
    sql = text("""
        select v.mes, v.cod_pdm, p.produto, v.cnpj, f.fornecedor, v.itens, v.valor_homologado
        from gold_vencedores_produto v
        left join dim_fornecedor f using (cnpj)
        left join dim_produto_compras p using (cod_pdm)
        where v.cod_pdm = any(:cods) and v.mes >= :desde
    """)
    with engine().connect() as c:
        return pd.read_sql(sql, c, params={"cods": list(cods), "desde": desde})


def _localizar(cnpjs: list[str]) -> dict:
    """SICAF de vários CNPJs em paralelo (~0,5 s cada); guarda na sessão para não consultar de novo."""
    from concurrent.futures import ThreadPoolExecutor
    guardados = st.session_state.setdefault("sicaf", {})
    faltam = [c for c in cnpjs if c not in guardados]

    def um(c):
        try:
            return c, _sicaf(c)
        except Exception:
            return c, None
    with ThreadPoolExecutor(max_workers=6) as ex:
        guardados.update(dict(ex.map(um, faltam)))
    return guardados


with aba_vender:
    st.caption("Prospecção B2B: diga o que o **seu cliente** vende ao governo (ex.: você vende farinha → seus "
               "clientes vendem pão, macarrão, biscoito). O radar lista as empresas que **ganharam licitações** "
               "desses produtos: elas compram insumos para entregar. Fonte: itens homologados no Compras.gov.br "
               "(federal e quem usa o sistema); guardamos os 5 maiores fornecedores de cada produto por mês.")
    produtos = carregar_produtos()
    if produtos is None or produtos.empty:
        st.info("Os dados de vencedores por produto ainda não estão disponíveis (rode o schema.sql, as permissões "
                "do DEPLOY.md e a coleta do Compras.gov.br).")
    else:
        c1, c2 = st.columns([3, 1])
        termo = c1.text_input("O que o seu cliente vende ao governo?", placeholder="ex.: pão, macarrão, uniforme")
        janela = c2.selectbox("Período", [6, 12, 24, 36], index=1, format_func=lambda n: f"últimos {n} meses")
        t = normalizar(pd.Series([termo.strip()])).iloc[0] if termo.strip() else ""
        if t:
            # palavra inteira (aceita plural com "s"): "pão" não pode achar "TAMPÃO"
            import re as _re
            padrao = r"\b" + r"\s+".join(_re.escape(w) + "s?" for w in t.split()) + r"\b"
            achados = produtos[produtos["busca"].str.contains(padrao, regex=True)].copy()
            if achados.empty:
                st.info("Nenhum produto do catálogo com esse nome. Tente o nome no singular ou mais genérico.")
            else:
                # nomes mais curtos primeiro: "PÃO" antes de "TORRADEIRA DE PÃO"
                achados = achados.assign(n=achados["produto"].str.len()).sort_values("n").head(60)
                rotulos = dict(zip(achados["produto"], achados["cod_pdm"]))
                escolhidos = st.multiselect("Produtos do catálogo (ajuste a seleção)", list(rotulos),
                                            default=list(rotulos)[:3])
                if escolhidos:
                    hoje = datetime.now(BRT).date()
                    desde = (pd.Timestamp(hoje.year, hoje.month, 1) - pd.DateOffset(months=janela)).date()
                    linhas = vencedores_produtos(tuple(rotulos[e] for e in escolhidos), desde)
                    if linhas.empty:
                        st.info("Nenhum vencedor desses produtos no período.")
                    else:
                        emp = (linhas.groupby("cnpj", as_index=False)
                               .agg(fornecedor=("fornecedor", "first"), itens=("itens", "sum"),
                                    valor_homologado=("valor_homologado", "sum"), ultimo=("mes", "max"),
                                    produtos=("produto", lambda s: ", ".join(sorted(set(s.dropna())))))
                               .sort_values("valor_homologado", ascending=False))
                        emp["documento"] = emp["cnpj"].map(_doc)
                        emp["ultimo"] = pd.to_datetime(emp["ultimo"]).dt.strftime("%m/%Y")
                        k1, k2, k3 = st.columns(3)
                        k1.metric("Empresas encontradas", f"{len(emp):,}".replace(",", "."))
                        k2.metric("Itens ganhos", f"{int(emp['itens'].sum()):,}".replace(",", "."))
                        k3.metric("Valor homologado", brl(emp["valor_homologado"].sum()))

                        # localização: SICAF das 30 primeiras (CNPJ; CPF fica de fora)
                        cnpjs = [c for c in emp["cnpj"].head(30) if len(str(c)) == 14 and str(c).isdigit()]
                        if st.button(f"📍 Buscar cidade, porte e contato das {len(cnpjs)} primeiras (SICAF)"):
                            with st.spinner("Consultando o SICAF…"):
                                _localizar(cnpjs)
                        sicaf = st.session_state.get("sicaf", {})
                        if any(c in sicaf for c in emp["cnpj"]):
                            info = lambda c, k: (sicaf.get(c) or {}).get(k)
                            emp["uf"] = [info(c, "ufSigla") for c in emp["cnpj"]]
                            emp["cidade"] = [info(c, "nomeMunicipio") for c in emp["cnpj"]]
                            emp["porte"] = [info(c, "porteEmpresaNome") for c in emp["cnpj"]]
                            emp["contato"] = [" · ".join(x for x in (info(c, "email"), info(c, "telefone")) if x)
                                              for c in emp["cnpj"]]
                            ufs = st.multiselect("Filtrar pela UF da empresa", sorted(emp["uf"].dropna().unique()))
                            if ufs:
                                emp = emp[emp["uf"].isin(ufs)]
                        colunas = ["documento", "fornecedor", "produtos", "itens", "valor_homologado", "ultimo"]
                        colunas += [c for c in ("uf", "cidade", "porte", "contato") if c in emp]
                        st.dataframe(emp[colunas].head(100), use_container_width=True, hide_index=True,
                                     column_config={"documento": "CNPJ", "fornecedor": "Empresa",
                                                    "produtos": "Produtos que vendeu", "itens": "Itens ganhos",
                                                    "valor_homologado": st.column_config.NumberColumn(
                                                        "Valor homologado (R$)", format="%.2f"),
                                                    "ultimo": "Última venda", "uf": "UF", "cidade": "Cidade",
                                                    "porte": "Porte", "contato": "Contato comercial"})
                        st.download_button("⬇️ Baixar lista (CSV)",
                                           emp[colunas].to_csv(index=False).encode("utf-8-sig"),
                                           "para_quem_vender.csv", "text/csv")

                        so_cnpj = emp[emp["cnpj"].str.fullmatch(r"\d{14}")].head(30)
                        if not so_cnpj.empty:
                            por_rotulo = {f"{(n or '?')[:60]} · {_doc(c)}": c
                                          for c, n in zip(so_cnpj["cnpj"], so_cnpj["fornecedor"])}
                            s1, s2 = st.columns([4, 1])
                            alvo = por_rotulo[s1.selectbox("Empresa", list(por_rotulo), key="vender_empresa",
                                                           label_visibility="collapsed")]
                            if s2.button("🔎 Ver detalhes", key="vender_detalhes", use_container_width=True):
                                st.session_state["vender_aberto"] = alvo
                            if st.session_state.get("vender_aberto") == alvo:
                                with st.container(border=True), st.spinner("Consultando o cadastro (SICAF)…"):
                                    mostrar_fornecedor(alvo)
                        st.caption("Dados públicos do governo. Antes de contatar, confira a empresa no CNPJ e "
                                   "respeite as regras de contato comercial (LGPD).")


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
                    if msg.get("modelo"):  # st.markdown não renderiza HTML (<sub>) por padrão
                        st.caption(f"modelo: {msg['modelo']}")
                    if msg.get("trechos"):
                        with st.expander("Trechos do edital usados"):
                            for t in msg["trechos"]:
                                st.markdown(f"**{_fonte(t)}**\n\n> {t['trecho'][:2000]}")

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
                    except Exception as e:
                        resposta, modelo = (f"_O modelo de IA não respondeu ({e}). Abaixo, os trechos mais "
                                            "ligados à pergunta._"), None
                conversa.append({"papel": "assistant", "texto": resposta, "trechos": trechos, "modelo": modelo})
                st.rerun()
