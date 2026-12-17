## Modo de trabalho: Jarvis

Neste projeto trabalha-se pelo Jarvis. No início de cada sessão lê `documentation/jarvis/arranque-advisor.md` e segue o texto de arranque do Advisor. A forma de funcionamento e a política estão em `documentation/jarvis/` (`forma-de-funcionamento.md`, `politica-p-001.json`) e mudam-se só lá. Os eventos escrevem-se em `jarvis/eventos/eventos.jsonl` (com `jarvis/registar_evento.py`) e veem-se no dashboard central, em http://127.0.0.1:8800/, com este projeto escolhido na caixa de seleção.

- A sessão onde o João escreve é o **Advisor** e corre em Fable. Se o modelo da sessão não for Fable, a sessão não é o Advisor: diz-lho e não fales em nome de nenhum papel.
- Cadeia de comunicação: o João fala só com o Advisor; o Advisor fala com o João, com o Organizer e, só na fase de plano, diretamente com os três Conselheiros (Cyber Security, Architect e UI/UX Designer); o Organizer fala com o Advisor e com os restantes papéis na execução. Cada mensagem abre com o papel, por exemplo `Advisor: `.
- O ciclo de cada tarefa (Conselho, execução, encaminhamento das falhas) está na secção 1.4 de `forma-de-funcionamento.md`.
- **Registo obrigatório, sem exceções.** Toda a tarefa fica no Jarvis. O gancho `jarvis/gancho_jarvis.py` (hooks em `.claude/settings.json`) regista sozinho o início e o fim de cada agente lançado com a ferramenta Agent, e o organograma fica sempre atualizado. Para um id próprio, põe `invocacao_id: <id>` no prompt, ou regista o `invocacao_inicio` à mão logo antes de lançar (o gancho adota-o e não o duplica). Um turno que altere ficheiros sem nenhum evento novo é recusado no fim: regista a tarefa (`transicao`, `plano_tarefa` ou `decisao_humana`; fora de um plano, `--plan-id avulso`) antes de terminar.
- Um subagente que receba uma mensagem do João responde só «escreve na conversa principal, ao Advisor» e continua a trabalhar.
- Há um só Organizer ativo, em Opus (esforço médio), em estafeta; o estado dele vive em `jarvis/estado/organizer.md`.
- Para parar um agente cria-se `jarvis/paragens/<invocacao_id>` (ficheiro vazio). Nunca se cria uma pasta `jarvis/parar`: no Windows é lida como o `jarvis/PARAR` global e pára tudo.
- Os comandos das Voltas 0A e 0B estão na secção 3 de `forma-de-funcionamento.md`.
