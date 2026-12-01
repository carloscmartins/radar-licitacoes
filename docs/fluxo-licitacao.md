# Fluxo de uma licitação, do início ao fim

Como corre uma compra pública pela Lei 14.133/2021, do planejamento do órgão ao pagamento da empresa.
A lei define as fases nesta ordem (art. 17): **preparatória → divulgação do edital → propostas e lances →
julgamento → habilitação → recursal → homologação**. Depois vêm o contrato e a execução.

Termos em **negrito** estão explicados no [glossário](glossario.md). 📡 marca onde o radar atua hoje ou pode atuar.
Prazos são os mínimos usuais da lei; o edital de cada licitação prevalece.

## Visão geral

```mermaid
flowchart TD
    subgraph P["1 · Fase preparatória (órgão)"]
        PCA["PCA<br/>plano anual de compras"] --> DFD["DFD<br/>pedido do setor"]
        DFD --> ETP["ETP<br/>estudo técnico"]
        ETP --> TR["TR ou Projeto Básico<br/>o que comprar"]
        TR --> PRECO["Pesquisa de preços<br/>valor estimado"]
        PRECO --> MINUTA["Minuta do edital<br/>+ parecer jurídico"]
    end

    subgraph D["2 · Divulgação"]
        PUB["Edital publicado<br/>PNCP + portal de compras"]
        ESC{"Esclarecimento ou<br/>impugnação?<br/>até 3 dias úteis antes"}
        RET["Edital retificado<br/>prazo reaberto"]
    end

    subgraph E["3 · Propostas e lances (empresa)"]
        LER["Ler edital, TR e anexos<br/>decidir se participa"]
        PROP["Cadastrar proposta<br/>antes da sessão"]
        SESSAO["Sessão pública<br/>lances: aberto / fechado"]
        MEEPP["Empate ficto ME/EPP<br/>se houver"]
    end

    subgraph J["4 · Julgamento"]
        NEG["Negociação com o<br/>arrematante"]
        ACEITE{"Proposta aceitável?<br/>preço exequível,<br/>atende o TR"}
    end

    subgraph H["5 · Habilitação"]
        DOCS["Arrematante envia documentos<br/>prazo curto, muitas vezes horas"]
        HAB{"Habilitado?<br/>jurídica, fiscal,<br/>econômica, técnica"}
        PROX["Convoca o<br/>próximo colocado"]
    end

    subgraph R["6 · Recursal"]
        INT{"Intenção de recurso<br/>na sessão?"}
        RAZ["Razões: 3 dias úteis<br/>Contrarrazões: 3 dias úteis"]
        DEC["Decisão do recurso"]
    end

    subgraph HO["7 · Encerramento"]
        ADJ["Adjudicação"] --> HOM["Homologação<br/>valor homologado"]
        HOM --> SRP{"Registro de<br/>preços (SRP)?"}
        ATA["Ata de Registro de Preços<br/>compras sob demanda + caronas"]
    end

    subgraph C["8 · Contrato e execução"]
        CONT["Contrato ou nota de empenho<br/>+ garantia, se exigida"]
        OF["Ordem de fornecimento / serviço"]
        EXEC["Entrega e fiscalização"]
        RECEB["Recebimento provisório<br/>e definitivo"]
        PAG["Nota fiscal → liquidação<br/>→ pagamento"]
    end

    MINUTA --> PUB
    PUB --> ESC
    ESC -- sim, e muda o edital --> RET --> PUB
    ESC -- não, ou só esclarece --> LER
    LER --> PROP --> SESSAO --> MEEPP --> NEG --> ACEITE
    ACEITE -- não --> PROX
    ACEITE -- sim --> DOCS --> HAB
    HAB -- não --> PROX --> NEG
    HAB -- sim --> INT
    INT -- sim --> RAZ --> DEC --> ADJ
    INT -- não --> ADJ
    SRP -- sim --> ATA --> CONT
    SRP -- não --> CONT
    CONT --> OF --> EXEC --> RECEB --> PAG
    EXEC -. "aditivo, reajuste,<br/>sanções" .-> CONT
```

## Etapa por etapa

| # | Etapa | Quem age | O que acontece | Prazo típico | 📡 Radar |
|---|---|---|---|---|---|
| 1 | **PCA** | Órgão | Lista do que o órgão pretende comprar no ano, publicada no PNCP | Anual | Prever licitações antes do edital (futuro) |
| 2 | **DFD → ETP → TR** | Órgão | Pedido do setor, estudo técnico e descrição do objeto | Semanas a meses | — |
| 3 | Pesquisa de preços | Órgão | Define o **valor estimado** (pode ser sigiloso) | — | Histórico de preços homologados (futuro) |
| 4 | Publicação do **edital** | Órgão | Edital + anexos no PNCP e no portal da disputa | Mínimo até a sessão: ~8 dias úteis (pregão, bens), ~10 (serviços comuns), ~3 (dispensa eletrônica) | ✅ **Coleta 3×/dia e alerta no Telegram** |
| 5 | Leitura e decisão | Empresa | Ler edital, TR e anexos; checar se atende a habilitação | Dias | 🔜 **RAG: resumo, checklist, riscos, "pergunte ao edital"** |
| 6 | **Esclarecimento / impugnação** | Empresa | Perguntar ou contestar regras do edital | Até **3 dias úteis** antes da abertura | Rascunho com IA (ideia de produto) |
| 7 | Retificação | Órgão | Se o edital muda o que afeta propostas, republica e reabre prazo | — | ✅ Endpoint `atualizacao` pega a mudança |
| 8 | **Proposta** | Empresa | Cadastrar preço, marca/modelo, prazo no portal | Antes da sessão | Preenchimento do modelo (ideia de produto) |
| 9 | **Sessão pública** | Ambos | Abertura, desclassificação de propostas fora do TR, **lances** | Dia e hora do edital | Lembrete da sessão (ideia de produto) |
| 10 | **Empate ficto ME/EPP** | Empresa | ME/EPP até 5% acima (pregão) pode cobrir o melhor lance | Minutos, na sessão | — |
| 11 | Negociação e **aceitação** | Agente/pregoeiro | Pede desconto, confere exequibilidade, pede proposta readequada | Horas | — |
| 12 | **Habilitação** | Arrematante | Envia certidões, balanço, atestados, declarações | Muitas vezes **horas** após a convocação | Cofre de certidões e checklist (ideia de produto) |
| 13 | Inabilitação | Órgão | Se falhar, convoca o próximo colocado | — | — |
| 14 | **Recurso** | Qualquer licitante | Intenção na sessão; razões em **3 dias úteis**; contrarrazões em mais 3 | ~1 a 3 semanas | Rascunho com IA (ideia de produto) |
| 15 | **Adjudicação e homologação** | Autoridade | Objeto atribuído ao vencedor; processo aprovado | — | `valorTotalHomologado` vira histórico de preço |
| 16 | **Ata de Registro de Preços** (se SRP) | Órgão + vencedor | Preço registrado por até 1 ano; compras quando o órgão precisar; outros órgãos podem aderir (**carona**) | Até 1 ano, prorrogável | Monitorar atas e caronas (futuro) |
| 17 | **Contrato / nota de empenho** | Ambos | Assinatura, **garantia** (caução, seguro-garantia, fiança) | Dias | — |
| 18 | Ordem de fornecimento / serviço | Órgão | Autoriza entregar ou começar | — | — |
| 19 | Execução e fiscalização | Empresa / fiscal | Entrega; fiscal confere; **aditivos**, **reajuste**, **sanções** se houver problema | Vigência do contrato | — |
| 20 | Recebimento e pagamento | Órgão | Recebimento provisório e definitivo → nota fiscal → liquidação → pagamento | Prazo do contrato (comumente até 30 dias) | — |

## Onde as empresas mais perdem licitações

1. **Não ficaram sabendo** a tempo → etapa 4 (o alerta resolve).
2. **Leram mal o edital** e a proposta foi desclassificada por não atender o TR → etapas 5 e 9.
3. **Certidão vencida ou documento faltando** na hora da habilitação → etapa 12.
4. **Perderam o prazo** de impugnação ou de recurso → etapas 6 e 14.
5. **Preço errado**: alto demais perde, baixo demais é inexequível ou dá prejuízo → etapas 8 e 11.
