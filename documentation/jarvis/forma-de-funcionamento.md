# Jarvis neste projeto: forma de funcionamento

Base: `Arquitetura_Jarvis_Multiagente_v6.md` (no Jarvis central, em `C:\PROJECTS\JARVIS\documentation\`, com o `.pdf` e o `.drawio`). Onde a v6 contrariar este ficheiro, vale este ficheiro; as diferenças estão na secção 2.1.

**Regra de manutenção:** a forma de funcionamento muda só aqui, em `documentation/jarvis/`. O que é máquina-legível está em `politica-p-001.json`, e o dashboard e os despachos leem-no de lá. Nada fica fixo no código de `jarvis/` nem em `.claude/agents`. Uma mudança de política é uma versão nova (`p-002`), nunca uma edição silenciosa da `p-001`.

**Uso:** só local, no PC do João. Nada de `jarvis/` se publica.

## 1. Quem faz o quê

| Papel | Modelo | Família | Nota |
| --- | --- | --- | --- |
| Advisor | Fable | Anthropic | Lidera o Conselho. Despachado como subagente com `model: fable`, ou a própria sessão do João em Fable. A ferramenta `advisor` não deixa escolher nem ver o modelo que responde, por isso não conta como Advisor do Jarvis |
| Organizer | Opus, esforço médio | Anthropic | Único e em estafeta (ver abaixo) |
| Modelo auxiliar do Organizer | Sonnet | Anthropic | Briefs de Escalamento e classificação de anomalias |
| Senior Cyber Security (Conselheiro) | Opus, esforço baixo | Anthropic | Parecer no plano; revisão do código na Volta 2 |
| Senior Architect (Conselheiro) | Opus, esforço baixo | Anthropic | Parecer no plano; revisão do código na Volta 1 |
| Senior UI/UX Designer (Conselheiro) | Opus, esforço baixo | Anthropic | Parecer no plano (fluxo, estados de cada ecrã, textos); revisão da interface na Volta D |
| Senior Tester (testes de aceitação) | Opus, esforço baixo | Anthropic | Escreve os testes a partir dos critérios da tarefa, antes do código |
| Senior Programmer | Sonnet | Anthropic | Escreve o código |
| Tester da Volta 3 (E2E) | Fable | Anthropic | Testes de ponta a ponta, antes da revisão final |
| Senior Reviewer (Volta 3) | Fable | Anthropic | Revisão final |

Os modelos escolhem-se para que o Programmer (Sonnet) nunca coincida com o Tester, com os Conselheiros nem com os revisores (Opus ou Fable). A política tem a mesma tabela em `roles`.

**Organizer único, em estafeta.** Há um só Organizer ativo, em Opus com esforço médio, com uma fila de tarefas. É ele que decide o que corre em paralelo e o que espera (as baterias de testes, as portas dos servidores e o browser nunca se usam por duas tarefas ao mesmo tempo). Os múltiplos são os restantes papéis, com tarefas pequenas e relatórios curtos; o Organizer não lê código nem ficheiros grandes, delega. O estado vive fora dele: nos eventos e num ficheiro de passagem, `jarvis/estado/organizer.md` (o que está feito, o que falta por ordem, commits, processos ligados, armadilhas), que ele mantém atualizado. Ao passar os 1 milhão de tokens de contexto termina, e o Advisor lança outro, que lê esse ficheiro e continua. Os papéis correm os testes e os servidores em primeiro plano, com tempo limite, e terminam o que arrancaram antes de entregar: um agente que deixa comandos em segundo plano pode ficar a acordar sozinho e a gastar quota. O Tester da Volta 3 e o Reviewer correm em Fable.

**Independência.** Os papéis podem ser da mesma família de modelos. O que nunca pode coincidir é o modelo e o contexto: quem revê (Voltas 1, 2, D e 3) não corre no modelo que escreveu o código nem vê a conversa de quem o escreveu, e o código e os testes de uma tarefa não são escritos pelo mesmo modelo nem no mesmo contexto. O Conselheiro que revê o código é sempre uma invocação nova, que não viu o parecer dado na fase de plano. O que a v6 diz sobre «famílias» fica sem efeito onde contrariar esta regra. A política tem o texto em `regras_de_independencia`. Uma invocação que quebre um destes invariantes conta como violação (uma vez, pelo `invocacao_id`) e leva `violacao_familia` a `true` no evento.

## 1.1 Cadeia de comunicação

Em vigor, com uma única exceção (regra 2):

1. O João fala **só com o Advisor**.
2. O Advisor fala com o João e com o Organizer. **Exceção:** na fase de plano, e só nela, o Advisor pede parecer diretamente aos três Conselheiros (Cyber Security, Architect e UI/UX Designer).
3. O Organizer fala com o Advisor e com os restantes papéis na execução (Tester, Programmer, Conselheiros quando revêem código, Tester da Volta 3 e Reviewer). Nunca fala com o João por sua iniciativa.
4. Os restantes papéis respondem só a quem os chamou: na fase de plano, os Conselheiros respondem ao Advisor; na execução, todos respondem ao Organizer.
5. **Conflito que precise do João:** o Organizer apresenta-o ao João e ao Advisor, numa mensagem dirigida aos dois. O João responde **ao Advisor**. A partir daí o Advisor passa a decisão ao Organizer e detalha o plano.
6. Toda a mensagem abre com o papel que fala, no formato `Papel: `. Nenhum papel fala em nome de outro, e um papel só fala se for mesmo esse papel e esse modelo. Se o modelo que está a falar não for o da tabela, o papel não fala: avisa-se a quebra da cadeia e espera-se que o João a corrija.

**Realização no Claude Code.** A sessão onde o João escreve é o Advisor, por isso corre em Fable (`/model` Fable). Na fase de plano, o Advisor lança os três Conselheiros como subagentes em Opus, em paralelo. Na execução, lança o Organizer como subagente em Opus, e o Organizer lança os restantes como subagentes nos modelos da tabela. Uma sessão noutro modelo (por exemplo Sonnet) não é nenhum destes papéis. Um subagente consegue lançar outros subagentes, por isso o Organizer despacha os restantes sozinho. O texto de arranque do Advisor está em `arranque-advisor.md`.

## 1.2 Parar agentes

O Organizer tem autoridade para mandar parar qualquer agente lançado por ele. A aplicação não deixa um subagente parar outro, por isso há dois caminhos:

- **Paragem cooperativa.** O Organizer cria `jarvis/paragens/<invocacao_id>` (um ficheiro vazio). Cada papel verifica, entre passos, se esse ficheiro existe com o seu `invocacao_id`; se existir, guarda o que tem, regista o fim da invocação com o resultado `parada` e termina. O brief de cada papel diz-lho. O ficheiro `jarvis/PARAR` continua a ser a paragem global. A pasta chama-se `paragens` e **nunca** `parar`, porque no Windows os nomes não distinguem maiúsculas: uma pasta `jarvis/parar` é lida como o `PARAR` global e pára tudo.
- **Paragem forçada.** Para um agente que não responde ou que ficou preso em ciclo, o Organizer pede ao Advisor, com o identificador e o motivo. O Advisor confirma só que o agente pertence a esse Organizer, pára-o de imediato e informa o João depois, sem lhe perguntar antes.

Os Conselheiros lançados pelo Advisor na fase de plano param-se pelo Advisor, pelos mesmos dois caminhos. Em qualquer dos casos fica um evento com quem mandou parar e porquê. Não se pára um agente de outro Organizer.

## 1.3 Pedidos ao João, com sinal sonoro

Sempre que o Advisor precisa de alguma coisa do João (uma decisão, uma aprovação, uma ação que só ele pode fazer), regista um evento `decisao_humana` com `resultado` `pendente`, um `pedido_id` único e a pergunta em `titulo`, numa frase. Quando o João responde, o Advisor regista outro `decisao_humana` com o mesmo `pedido_id` e o resultado (`aprovado`, `recusado`, `risco_aceite` ou `respondido`). Um pedido com `pendente` e sem resposta está à espera do João; uma tarefa em `a_aguardar_humano` também conta.

O dashboard mostra no topo uma faixa «À espera do João» com os pedidos e as tarefas pendentes, põe o número no título do separador e dá um sinal sonoro quando aparece um pedido novo, repetido de dois em dois minutos enquanto houver pendentes por ver. O som liga-se num interruptor da página (o browser só deixa tocar depois de um clique) e cada pedido tem um botão «Visto», que cala a repetição sem o dar por respondido.

## 1.4 Ciclo de uma tarefa

### Fase de plano: o Conselho

1. O Advisor escreve o rascunho do plano e envia-o, diretamente e em paralelo, aos três Conselheiros: Senior Cyber Security, Senior Architect e Senior UI/UX Designer. Há uma invocação por Conselheiro e por plano, e cada um responde tarefa a tarefa (etapa `parecer`).
2. Todos dão parecer em todas as tarefas. Quando a dimensão não se aplica, escrevem `NA: <razão numa linha>`. Um NA sem razão não é aceite.
3. Nas tarefas com interface, o UI/UX Designer define o fluxo, os estados de cada ecrã (vazio, a carregar, erro, sem rede) e os textos exatos.
4. O Advisor compila cada tarefa com todos os pareceres (incluindo os NA), os critérios de aceitação, o contrato (nomes, caminhos, respostas e mensagens), as dependências, o âmbito de escrita e o risco. Os pareceres ficam em `jarvis/artefactos/<plan_id>/parecer/`.
5. O Advisor entrega o plano ao Organizer.

### Execução

| Passo | Etapa | Quem | O quê | Verde | Vermelho |
| --- | --- | --- | --- | --- | --- |
| 1 | `testes_aceitacao` | Senior Tester | Escreve os testes de aceitação a partir dos critérios, antes do código. Os testes ficam selados (`contract_hash`) | Passo 2 | Advisor, se um critério não se puder testar |
| 2 | `implementacao` | Programmer | Implementa até os testes passarem, sem os alterar. Vários Programmers só em tarefas diferentes ou em ficheiros separados | Passo 3 | |
| 3 | `volta_0a`, `volta_0b` | Organizer, por comando | Testes afetados (0A) e suite completa (0B). Nenhuma revisão por modelo começa antes de as duas estarem verdes | Passo 4 | Programmer |
| 4 | `volta_1`, `volta_2`, `volta_designer` | Architect, Cyber Security e UI/UX Designer, em paralelo | Revisão do código, só pelos Conselheiros que não deram NA. Cada um numa invocação nova | Passo 5 | Regra R1 |
| 5 | `volta_3` | Tester da Volta 3 | Testes de ponta a ponta, uma suite de cada vez por stack | Passo 6 | Regra R2 |
| 6 | `volta_3` | Senior Reviewer | Revisão final, só com o passo 5 verde | Tarefa `aprovada`, passo 7 | Regra R3 |
| 7 | `integracao` | Organizer | Fila de integração, a mais antiga primeiro: rebase, Volta 0A completa, Volta 0B das partes afetadas e testes de fumo E2E. Nas tarefas de risco alto (autenticação, infraestrutura, CI, política, dados), o João aprova antes da entrada no `main` | Tarefa `integrada` | Advisor |

O UI/UX Designer revê capturas de ecrã das interfaces web. Onde ainda não houver capturas automáticas (por exemplo numa app móvel), revê o código da interface e os textos.

### Regras de encaminhamento

**R1. Um Conselheiro reprova (passo 4).** Para cada problema, pergunta: «Para corrigir isto, o que tem de mudar: o código ou a tarefa?»

- Muda só o **código** (a tarefa estava certa e o Programmer fez diferente ou mal): vai para o Programmer.
- Tem de mudar a **tarefa** (o Programmer fez o que a tarefa pedia, mas o pedido está errado ou contraria o parecer dado na fase de plano): vai para o Advisor.
- Na dúvida, código. Se o Programmer já falhou 2 vezes o mesmo problema, vai para o Advisor.

Para cada problema escreve: `vai para` (PROGRAMMER ou ADVISOR), `onde` (ficheiro:linha, ou ecrã no caso do UI/UX Designer), `problema` e `correção`.

**R2. O E2E falha (passo 5).** Classifica por esta ordem e pára na primeira resposta «sim»:

1. **AMBIENTE:** a falha vem da stack, dos dados ou da execução, e não do código (stack em baixo, dados de outra corrida, duas suites em simultâneo, tempo esgotado)? O Organizer corrige o ambiente e repete a suite. Não conta como ronda.
2. **ESPECIFICAÇÃO:** o código faz o que a tarefa pede, mas o critério está ambíguo, contraditório, impossível ou omite um caso? Vai para o Advisor. O Programmer não muda testes selados nem decide comportamento.
3. **CÓDIGO:** o comportamento não cumpre um critério, ou partiu algo que antes passava? Vai para o Programmer, com o teste que falhou, o esperado e o obtido. Esgotadas as 2 rondas, vai para o Advisor.

Na dúvida entre 2 e 3, escolhe 3. O relatório de falha leva sempre: `classificacao` (AMBIENTE, ESPECIFICACAO ou CODIGO), `suite e teste`, `esperado`, `obtido`, `evidencia` (caminho do artefacto com a saída) e `porque nao e das categorias anteriores` (uma frase).

**R3. O Reviewer encontra um problema (passo 6).** Decide primeiro se **bloqueia** a entrada no `main`.

- Bloqueia se dá resultado errado, perde ou expõe dados, abre falha de segurança, ou falha um critério da tarefa. Nesse caso aplica a pergunta de R1: código (Programmer) ou tarefa (Advisor).
- Não bloqueia (melhoria, limpeza, caso raro sem dano): aprova e regista como «nota para tarefa futura», que vai para o Advisor.

### Depois de uma correção

- **Código corrigido:** repetem-se as Voltas 0A e 0B, e depois a etapa que reprovou. Se reprovou no passo 4, voltam só os Conselheiros que reprovaram. Se reprovou no passo 5, repete-se o E2E. Se reprovou no passo 6, repetem-se o E2E e o Reviewer.
- **Tarefa mudada pelo Advisor:** a tarefa volta ao passo 1 (o Tester atualiza os testes) e faz o caminho todo.
- **Ambiente corrigido:** repete-se só a suite.

### Limites do ciclo

- No máximo 2 rondas de retrabalho por etapa (`retrabalho_max_por_volta`) e 6 implementações por tarefa (`implementacoes_max_por_tarefa`). Esgotado um limite, vai para o Advisor.
- Depois da fase de plano, cada ida ao Advisor conta como a consulta da tarefa (`consultas_advisor_por_tarefa`). Uma segunda necessidade na mesma tarefa vai ao João, como `decisao_humana`.
- Quando a correção exige escolher comportamento, o Advisor pergunta ao João.

## 2. A versão leve

Esta fase corre sem PostgreSQL por projeto, sem proxy nem adapters. O que se mantém e o que o substitui:

| v6 | Aqui |
| --- | --- |
| Papéis, Voltas 0A, 0B, 1, 2 e 3, níveis de risco | Os da v6, com as diferenças da secção 2.1 |
| Regras de independência | As da secção 1; o dashboard conta cada violação e o alvo é zero |
| Limites de retrabalho, tentativas, orçamento e consulta única ao Advisor | Iguais (parâmetros no `.json`), aplicados como na secção 1.4 |
| Auditoria humana de 20 %, teto de 5 decisões pendentes, paragem global | Iguais; a paragem é o ficheiro `jarvis/PARAR` |
| Fila e estado em PostgreSQL | Ficheiros em `jarvis/estado/`, só o Organizer escreve |
| Tabela de eventos | `jarvis/eventos/eventos.jsonl`, só acrescenta linhas |
| Artifact Store | `jarvis/artefactos/<plan_id>/<task_id>/<etapa>/<tentativa>/`, com o SHA-256 no evento; os pareceres do plano em `jarvis/artefactos/<plan_id>/parecer/` |
| Worktree por tarefa | `git worktree` em `jarvis/trabalho/` (fora do git) |
| Worker Adapters e contentores | Subagentes do Claude Code com as ferramentas mínimas do papel |
| Voltas 0A e 0B | Os testes e verificações que o projeto já tem (secção 3) |
| Mutation testing, SAST, Fast-Track ativo, Merge Trains, canário, conjunto de avaliação | Fora desta fase. O Fast-Track só regista a elegibilidade, em sombra. Os campos ficam nos eventos para quando entrarem |

## 2.1 Diferenças em relação à v6

1. **Conselho na fase de plano.** O Cyber Security, o Architect e o UI/UX Designer dão parecer sobre todas as tarefas antes de o plano chegar ao Organizer, com NA justificado onde não se aplica (secção 1.4).
2. **Senior UI/UX Designer.** Papel novo: Conselheiro no plano e revisor da interface na Volta D (`volta_designer`).
3. **Revisões de código em paralelo.** As Voltas 1, 2 e D correm em paralelo depois de 0A e 0B verdes, e só pelos Conselheiros que não deram NA. Na v6, as Voltas 1 e 2 correm em série.
4. **Cadeia de comunicação.** O Advisor fala diretamente com os Conselheiros, só na fase de plano (secção 1.1).
5. **Critérios e contrato na tarefa.** Cada tarefa leva critérios de aceitação e contrato escritos pelo Advisor, e é deles que o Tester parte.
6. **Encaminhamento das falhas.** As regras R1, R2 e R3 decidem se uma falha vai para o Programmer, para o Advisor ou para o Organizer, e o que se repete depois de cada correção.
7. **Independência por modelo e contexto**, e não por família (secção 1).

## 3. Voltas 0A e 0B deste projeto

Tabela por preencher: ao anexar o projeto, trocar cada `A PREENCHER` pelo comando real, a correr a partir da raiz do projeto. A Volta 0A corre só os testes afetados pela tarefa, rápida (alvo na política: `alvo_volta_0a_segundos`). A Volta 0B corre a suite completa e as verificações de qualidade. Os mesmos dois comandos vão para `voltas_0a_0b` em `politica-p-001.json`.

| Projeto ou parte | Volta 0A | Volta 0B |
| --- | --- | --- |
| Node com node:test | `node --test <ficheiros afetados em test/>` | `npm test` |

Dois exemplos de como fica preenchido (não valem para este projeto até serem copiados para a tabela acima):

| Exemplo | Volta 0A | Volta 0B |
| --- | --- | --- |
| Site PHP com PHPUnit | `vendor/bin/phpunit tests/Unit/CarrinhoTest.php` (só os ficheiros afetados) | `vendor/bin/phpunit` (suite completa) |
| Scripts Python com pytest e cobertura | `python -X utf8 -m pytest -p no:warnings -o addopts="" tests/test_carrinho.py` (só os ficheiros afetados) | `python -X utf8 -m pytest -p no:warnings -o addopts="" --cov=scripts --cov-fail-under=90` (suite completa com cobertura mínima de 90 %) |

Se o projeto correr os testes dentro de um contentor, o comando leva o prefixo do contentor (por exemplo `docker exec -w /var/www <contentor> ...`). Os testes nunca escrevem em dados reais: só em pastas temporárias.

## 4. Eventos

Cada transição, invocação, volta, decisão humana, quota e auditoria é uma linha JSON em `jarvis/eventos/eventos.jsonl`, escrita com `python -X utf8 jarvis/registar_evento.py --tipo ... `. Os campos estão em `politica-p-001.json`. Só se acrescenta; uma correção é um evento novo. O dashboard só lê.

**Agentes ao vivo.** Cada invocação tem dois registos: um `invocacao_inicio` antes de o papel ser lançado e um `invocacao` quando ele devolve, os dois com o mesmo `invocacao_id`. O campo `pai` leva o `invocacao_id` de quem o lançou (vazio quando foi o Advisor) e `a_fazer` leva uma linha a dizer o que o papel vai fazer. O Advisor regista o início e o fim do Organizer e dos Conselheiros que consulta na fase de plano (etapa `parecer`); o Organizer regista os dos restantes papéis. Uma invocação com início e sem fim está a correr. É com isto que o dashboard desenha a árvore João, Advisor, Organizer e restantes. O registo é garantido pelo gancho `jarvis/gancho_jarvis.py` (hooks do Claude Code em `.claude/settings.json`): cada lançamento com a ferramenta Agent fica com início e fim, e o `pai` vem de quem lançou. Um `invocacao_inicio` registado à mão logo antes do lançamento, ou um `invocacao_id: <id>` no prompt, é adotado pelo gancho sem duplicar; o fim que o gancho escreve leva a duração, e um fim posterior com os tokens corrige-o (conta o último). Um turno que altere ficheiros sem nenhum evento novo é recusado no fim.

**Falhas encaminhadas.** Uma volta reprovada regista um evento `volta` com `classificacao` (`codigo`, `tarefa`, `ambiente`, `especificacao` ou `nao_bloqueia`) e `vai_para` (`programmer`, `advisor` ou `organizer`), para se poder contar quantas falhas de cada tipo houve.

**Quadro de tarefas.** Quando recebe um plano, o Organizer regista um `plano_tarefa` por cada tarefa, com `task_id`, `titulo`, `deps`, `risco` e o papel que a executa. Uma tarefa com `plano_tarefa` e sem nenhuma transição está por fazer. O dashboard arruma as tarefas em colunas (por fazer, em curso, feitas, fora) pelo mapa `dashboard.colunas` da política.

**Medir os Organizers.** O Advisor regista o fim de cada Organizer com os tokens e os passos que a aplicação lhe reporta, para a camada de custo do dashboard mostrar onde se gasta.

## 5. Dashboard

O dashboard é o do Jarvis central, em `http://127.0.0.1:8800/`, com este projeto escolhido na caixa de seleção; não há dashboard por projeto. Só lê, está publicado só em `127.0.0.1` e corre no contentor `jarvis-painel`, que arranca com o Docker. Mostra a barra de topo (decisões humanas pendentes, trabalho humano face ao teto, tarefas à espera de quota, custo, violações de independência) e as camadas de custo e valor, fluxo, qualidade e aprendizagem. O central lê daqui `documentation/jarvis/politica-p-001.json` e `jarvis/eventos/eventos.jsonl`, por isso estes dois caminhos não se mudam.

## 6. Decisões ainda em aberto

- Quais os caminhos sensíveis, partilhados e ligados a E2E deste projeto (decisão 5 da v6), a registar em `caminhos` na política.
- Os comandos reais das Voltas 0A e 0B (secção 3).
