# Glossário de licitações

Termos comuns em editais e no PNCP, na ordem em que aparecem num processo de compra pública.
⭐ marca os que mais importam para o radar. Entre crases, o nome do campo na API do PNCP quando existe.

Base legal: Lei 14.133/2021 (nova lei de licitações) e Lei Complementar 123/2006 (ME/EPP).
Valores e prazos citados são os usuais da lei; o edital de cada licitação sempre prevalece.

## 1. Antes do edital (planejamento do órgão)

| Termo | O que é |
|---|---|
| **PCA (Plano de Contratações Anual)** | Lista do que o órgão pretende comprar no ano. Fica no PNCP e permite **prever licitações** antes de saírem |
| **DFD (Documento de Formalização da Demanda)** | O pedido interno de um setor: "precisamos de X" |
| **ETP (Estudo Técnico Preliminar)** | Estudo que justifica a compra: problema, soluções possíveis, estimativa de custo |
| ⭐ **TR (Termo de Referência)** | Documento que **descreve o que será comprado**: especificações técnicas, quantidades, prazos e local de entrega, garantia, obrigações. Para **bens e serviços** |
| **Projeto Básico / Projeto Executivo** | O equivalente ao TR para **obras e serviços de engenharia**: plantas, memoriais, planilhas |
| **Matriz de riscos** | Tabela que define quem arca com cada risco (órgão ou contratada). Comum em obras grandes |

## 2. O edital e seus anexos

| Termo | O que é |
|---|---|
| ⭐ **Edital** | As "regras do jogo": como participar, prazos, critério de julgamento, exigências de habilitação, sanções. O TR, a minuta de contrato e os modelos vão como **anexos** |
| ⭐ **Objeto** (`objetoCompra`) | O que está sendo comprado, em uma frase. É o texto que o radar usa para os alertas |
| **Minuta do contrato / da ata** | Rascunho do contrato que o vencedor vai assinar |
| **Modelos (anexos)** | Formulários de proposta e de declarações que o licitante preenche |
| ⭐ **Item / Lote / Grupo** | Divisões da licitação. Item = uma coisa; lote ou grupo = vários itens que um só vencedor leva. A empresa pode disputar só os itens que lhe interessam |
| **CATMAT / CATSER** | Catálogos federais de códigos de materiais e serviços; cada item do TR costuma ter um |
| ⭐ **Valor estimado** (`valorTotalEstimado`) | Quanto o órgão calcula gastar. Pode ser **sigiloso** (orçamento sigiloso) até o fim da disputa; no radar aparece como "n/d" |
| ⭐ **SRP — Sistema de Registro de Preços** (`srp`) | O órgão **não compra de imediato**: registra um preço e compra **quando precisar** durante a validade |
| ⭐ **Ata de Registro de Preços (ARP)** | Documento que registra o preço vencedor no SRP. Vale até 1 ano, prorrogável |
| **Órgão gerenciador / participante / carona** | Quem conduz o SRP / quem entrou junto / quem **adere depois** a uma ata de outro órgão (permite vender de novo sem nova licitação) |

## 3. Como se julga

| Termo | O que é |
|---|---|
| **Critério de julgamento** | Menor preço, maior desconto, técnica e preço, melhor técnica, maior lance (leilão) ou maior retorno econômico |
| **Modo de disputa** (`modoDisputaNome`) | **Aberto** (lances públicos sucessivos), **fechado** (proposta única e secreta) ou **aberto e fechado** (combinação) |
| **Exequibilidade / inexequibilidade** | Se o preço é **possível de cumprir**; preço baixo demais pode ser desclassificado como inexequível |
| **Sobrepreço / superfaturamento** | Preço acima do mercado na proposta / pagamento acima do devido na execução. Termos de controle (TCU) |

## 4. Quem conduz

| Termo | O que é |
|---|---|
| **Agente de contratação** | Servidor que conduz a licitação (Lei 14.133) |
| **Pregoeiro** | O agente de contratação no pregão |
| **Comissão de contratação** | Grupo de servidores, em licitações mais complexas |
| **UASG** | Código da unidade compradora no sistema federal (Compras.gov.br) |

## 5. Participando

| Termo | O que é |
|---|---|
| ⭐ **Pedido de esclarecimento** | Pergunta formal ao órgão sobre o edital. Até **3 dias úteis** antes da abertura |
| ⭐ **Impugnação** | Contestar uma regra do edital que restringe a competição ou é ilegal. Mesmo prazo |
| ⭐ **Proposta** | O que a empresa oferece: preço, marca e modelo, prazo, validade. Cadastrada no portal **antes** da sessão |
| **Sessão pública** | O momento da disputa no portal, com dia e hora marcados |
| **Lance** | Cada nova oferta durante a disputa aberta |
| **Arrematante** | O 1º colocado após os lances; é chamado a enviar a **proposta readequada** (ajustada ao preço final) e os documentos |
| **Negociação** | O pregoeiro pode pedir desconto ao arrematante |
| **Aceitação** | O órgão aprova a proposta do arrematante |

## 6. Habilitação (provar que a empresa pode ser contratada)

| Termo | O que é |
|---|---|
| ⭐ **Habilitação** | Checagem da empresa. Na Lei 14.133 vem, em regra, **depois** do julgamento e só do 1º colocado |
| **Habilitação jurídica** | Contrato social, CNPJ, documento do representante |
| **Habilitação fiscal, social e trabalhista** | As certidões abaixo |
| ⭐ **CND / CPEN** | Certidão Negativa (ou Positiva com Efeito de Negativa) de débitos federais (Receita + PGFN); há também a estadual e a municipal |
| ⭐ **CRF** | Certificado de Regularidade do FGTS (Caixa) |
| ⭐ **CNDT** | Certidão Negativa de Débitos Trabalhistas (TST) |
| **Habilitação econômico-financeira** | Balanço patrimonial, certidão de falência e índices |
| **Índices LG / SG / LC** | Liquidez Geral, Solvência Geral, Liquidez Corrente; em geral o edital exige que sejam maiores que 1 |
| **Capital social / patrimônio líquido mínimo** | Exigência de até 10% do valor estimado, em compras maiores |
| ⭐ **Habilitação técnica** | Provar que a empresa **já fez algo parecido** |
| ⭐ **Atestado de capacidade técnica** | Declaração de um cliente anterior: "a empresa X nos forneceu Y na quantidade Z". O edital pode exigir uma parcela do quantitativo (ex.: 50%) |
| **CAT / ART** | Certidão de Acervo Técnico / Anotação de Responsabilidade Técnica, emitidas pelo **CREA**. Obrigatórias em engenharia, inclusive mineração |
| ⭐ **SICAF** | Cadastro federal de fornecedores. Em dia, dispensa reenviar boa parte das certidões nas licitações federais |
| **CRC** | Certificado de Registro Cadastral: o equivalente ao SICAF em estados e municípios |
| ⭐ **Declarações** | Textos padronizados que a empresa assina: enquadramento ME/EPP, não emprega menor (CF art. 7º, XXXIII), inexistência de fato impeditivo, reserva de cargos para PcD etc. |

## 7. Benefícios para empresas pequenas (LC 123)

| Termo | O que é |
|---|---|
| ⭐ **ME / EPP** | Microempresa e Empresa de Pequeno Porte, com tratamento diferenciado |
| **Licitação exclusiva** | Itens de até **R$ 80 mil** são, em regra, só para ME/EPP |
| **Cota reservada** | Até 25% de um item divisível reservado para ME/EPP |
| **Empate ficto** | ME/EPP com preço até 10% acima (5% no pregão) do vencedor de grande porte pode cobrir a oferta |
| **Regularização tardia** | ME/EPP pode apresentar certidão com pendência e regularizar depois, em prazo curto |

## 8. Depois da disputa

| Termo | O que é |
|---|---|
| ⭐ **Recurso** | Contestar o resultado. Intenção manifestada na sessão; razões em **3 dias úteis** |
| **Contrarrazões** | A resposta do vencedor ao recurso de outro licitante |
| **Adjudicação** | O objeto é atribuído oficialmente ao vencedor |
| ⭐ **Homologação** (`valorTotalHomologado`) | A autoridade aprova todo o processo. O valor homologado serve de histórico de preço |
| **Nota de empenho** | Reserva do dinheiro no orçamento; na prática, o "pedido de compra" do governo |
| **Ordem de fornecimento / de serviço** | Autorização para entregar ou começar |
| **Contrato** | Pode ser substituído pela nota de empenho em compras simples |
| **Garantia contratual** | Caução, seguro-garantia ou fiança bancária, normalmente até 5% do valor (pode ser mais em obras) |
| **Fiscal / gestor do contrato** | Servidores que acompanham a entrega |
| **Aditivo** | Alteração do contrato: prazo, quantidade (até 25%), valor |
| **Reajuste / repactuação / reequilíbrio** | Atualizar o preço: por índice / por custos de mão de obra / por fato imprevisível |

## 9. Sanções

| Termo | O que é |
|---|---|
| **Advertência** | A mais leve |
| **Multa** | Percentual definido no edital ou contrato |
| ⭐ **Impedimento de licitar** | Até 3 anos, no ente que aplicou |
| ⭐ **Declaração de inidoneidade** | De 3 a 6 anos, **em todo o país**. Aplicada, entre outros casos, por declaração ou documento falso |

## 10. Modalidades no PNCP (`modalidadeId` / `modalidadeNome`)

O radar coleta **6, 4 e 8**. Lista oficial completa em `https://pncp.gov.br/api/pncp/v1/modalidades`.

| Código | Modalidade | Para quê |
|---|---|---|
| ⭐ **6** | Pregão Eletrônico | Bens e serviços **comuns**; disputa por lances de preço. A mais usada |
| 7 | Pregão Presencial | O mesmo, presencial (exceção) |
| ⭐ **4** | Concorrência Eletrônica | Obras, engenharia e serviços **especiais**; pode julgar por técnica |
| 5 | Concorrência Presencial | O mesmo, presencial |
| 3 | Concurso | Trabalho técnico, científico ou artístico, com prêmio |
| 1 / 13 | Leilão Eletrônico / Presencial | O governo **vende** bens |
| 2 | Diálogo Competitivo | Inovação: o órgão discute soluções com empresas antes da disputa |
| ⭐ **8** | Dispensa | Sem licitação completa: valor baixo, emergência, licitação fracassada. Costuma ter disputa eletrônica **rápida** |
| 9 | Inexigibilidade | Competição impossível: fornecedor exclusivo, notória especialização |
| 12 | Credenciamento | Cadastra todos os interessados que cumprem os requisitos, sem disputa |
| 11 / 10 / 14 / 15 | Pré-qualificação / Manifestação de interesse / Inaplicabilidade / Chamada pública | Procedimentos auxiliares e casos especiais |
| 16 a 20 | Versões internacionais | Abertas a empresas estrangeiras |

## 11. Sistemas e siglas do ecossistema

| Termo | O que é |
|---|---|
| ⭐ **PNCP** | Portal Nacional de Contratações Públicas — a fonte do radar. Todo órgão é obrigado a publicar nele |
| ⭐ **Número de controle PNCP** (`numeroControlePNCP`) | Identificador único da contratação: `CNPJ-1-sequencial/ano`. É a chave primária da bronze |
| **Compras.gov.br** (antigo ComprasNet) | Portal federal onde ocorrem as sessões |
| **BLL, BNC, Licitanet, Portal de Compras Públicas, Licitações-e (BB)** | Portais privados ou de bancos, muito usados por estados e municípios |
| **Lei 14.133/2021** | Lei de licitações atual; a **Lei 8.666/93** foi revogada, mas aparece em contratos antigos |
| **IN SEGES** | Instruções normativas federais que detalham a lei |
| **TCU** | Tribunal de Contas da União; seus **acórdãos** orientam a aplicação das regras |

> Veja também: [fluxo da licitação do início ao fim](fluxo-licitacao.md).
