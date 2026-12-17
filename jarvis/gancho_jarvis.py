"""Gancho do Jarvis para o Claude Code: o organograma e o registo de tarefas sem depender da memoria do modelo.

Chamado pelos hooks de `.claude/settings.json` com um argumento, o nome do momento:

    pre       PreToolUse do Agent: regista o `invocacao_inicio` (ou adota o que ja foi registado a mao)
              e recusa o lancamento com `jarvis/PARAR` presente.
    inicio    SubagentStart: liga o agent_id do subagente a sua invocacao (para o `pai` dos netos).
    pos       PostToolUse do Agent: regista o fim (`invocacao`) com a duracao, se ainda nao houver fim.
    fim       SubagentStop: regista o fim dos subagentes em segundo plano, se ainda nao houver fim.
    pedido    UserPromptSubmit: marca onde estava o eventos.jsonl no inicio do turno.
    parar     Stop: recusa terminar um turno que alterou ficheiros sem nenhum evento novo no Jarvis.

Regras: nunca duplica um evento (le o ficheiro antes de escrever); nunca rebenta a sessao (um erro
proprio fica em `jarvis/estado/gancho/erros.log` e o gancho deixa passar); escreve so pelo
`registar_evento.registar`, que valida contra a politica.
"""
import datetime
import json
import pathlib
import re
import sys
import time
import traceback

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "jarvis"))
import registar_evento as reg  # noqa: E402

ESTADO = RAIZ / "jarvis" / "estado" / "gancho"
ADOTAR_ATE_S = 300          # um invocacao_inicio registado a mao ate 5 min antes do lancamento e adotado
MAX_RECUSAS_NO_FIM = 3      # quantas vezes seguidas o Stop recusa antes de deixar passar com aviso
FERRAMENTAS_QUE_ALTERAM = ("Edit", "Write", "MultiEdit", "NotebookEdit")

# nomes humanos dos papeis, para reconhecer o papel na descricao ou no prompt
SINONIMOS = (
    ("organizer_auxiliar", r"organizer[ _-]auxiliar"),
    ("organizer", r"\borganizer\b"),
    ("senior_cyber_security", r"cyber"),
    ("senior_ui_ux_designer", r"designer|ui/ux|ui_ux"),
    ("senior_architect", r"architect|arquitet"),
    ("tester_volta_3", r"volta[ _-]?3"),
    ("senior_tester", r"\btester\b"),
    ("senior_programmer", r"programmer|programador"),
    ("senior_reviewer", r"reviewer|revisor"),
    ("advisor", r"\badvisor\b"),
)


# ---------------------------------------------------------------- apoio

def _agora():
    return datetime.datetime.now(datetime.timezone.utc)


def _instante(ts):
    try:
        return datetime.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None


def _ler_eventos():
    try:
        texto = reg.EVENTOS.read_text(encoding="utf-8")
    except OSError:
        return []
    eventos = []
    for linha in texto.splitlines():
        try:
            e = json.loads(linha)
        except ValueError:
            continue
        if isinstance(e, dict):
            eventos.append(e)
    return eventos


def _tamanho_eventos():
    try:
        return reg.EVENTOS.stat().st_size
    except OSError:
        return 0


def _politica():
    return reg.carregar_politica()


def _ficheiro(nome):
    ESTADO.mkdir(parents=True, exist_ok=True)
    return ESTADO / (re.sub(r"[^A-Za-z0-9._-]", "_", nome) + ".json")


def _ler(nome, defeito=None):
    try:
        return json.loads(_ficheiro(nome).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return defeito


def _gravar(nome, dados):
    destino = _ficheiro(nome)
    tmp = destino.with_suffix(".tmp%d" % (time.time_ns() % 1000000))
    tmp.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    tmp.replace(destino)


def _invocacoes_do_gancho():
    """Ficheiros inv-*.json: uma por lancamento visto pelo gancho."""
    if not ESTADO.exists():
        return []
    lista = []
    for f in ESTADO.glob("inv-*.json"):
        try:
            lista.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return lista


def _id_da_invocacao_do_agente(agent_id):
    """invocacao_id do subagente com este agent_id, ou '' (o Advisor, a sessao principal)."""
    if not agent_id:
        return ""
    for inv in _invocacoes_do_gancho():
        if agent_id in (inv.get("agent_id"), inv.get("agent_id_provisorio")):
            return inv.get("invocacao_id") or ""
    return ""


def _papel(tool_input, roles):
    tipo = str(tool_input.get("subagent_type") or "")
    if tipo in roles:
        return tipo, None
    prompt = str(tool_input.get("prompt") or "")
    explicito = re.search(r"\brole\s*[:=]\s*([a-z_0-9]+)", prompt)
    if explicito and explicito.group(1) in roles:
        return explicito.group(1), None
    texto = (str(tool_input.get("description") or "") + "\n" + prompt[:600]).lower()
    for role, padrao in SINONIMOS:
        if role in roles and re.search(padrao, texto):
            return role, None
    return "organizer_auxiliar", "papel nao identificado pelo gancho (subagent_type=%s)" % (tipo or "general-purpose")


def _id_explicito(prompt):
    m = re.search(r"^\s*invocacao_id\s*:\s*`?([A-Za-z0-9][A-Za-z0-9._-]*)`?\s*$", prompt or "", re.MULTILINE)
    return m.group(1) if m else None


def _ja_existe(eventos, tipo, invocacao_id):
    return any(e.get("evento") == tipo and e.get("invocacao_id") == invocacao_id for e in eventos)


def _adotavel(eventos, pai, adotados, role, role_seguro):
    """O invocacao_inicio mais antigo, sem fim, do mesmo pai, registado ha menos de ADOTAR_ATE_S e ainda nao
    adotado; com o papel reconhecido, so um do mesmo papel (tres Conselheiros lancados juntos nao se trocam)."""
    fechados = {e.get("invocacao_id") for e in eventos if e.get("evento") == "invocacao"}
    agora = _agora()
    candidatos = []
    for e in reversed(eventos):
        if e.get("evento") != "invocacao_inicio":
            continue
        quando = _instante(e.get("ts"))
        if quando is None or (agora - quando).total_seconds() > ADOTAR_ATE_S:
            break
        id_ = e.get("invocacao_id")
        if id_ in fechados or id_ in adotados or (e.get("pai") or "") != (pai or ""):
            continue
        if role_seguro and e.get("role") != role:
            continue
        candidatos.append(e)
    return candidatos[-1] if candidatos else None


def _saida(dados):
    sys.stdout.write(json.dumps(dados, ensure_ascii=False))


# ---------------------------------------------------------------- momentos

def pre(entrada):
    if entrada.get("tool_name") != "Agent":
        return
    if reg.PARAR.exists():
        _saida({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": "Jarvis: paragem global ativa (jarvis/PARAR). Nenhum agente novo."}})
        return
    tool_input = entrada.get("tool_input") or {}
    politica = _politica()
    eventos = _ler_eventos()
    pai = _id_da_invocacao_do_agente(entrada.get("agent_id"))
    adotados = {inv.get("invocacao_id") for inv in _invocacoes_do_gancho()}

    role, nota = _papel(tool_input, set(politica.get("roles", [])))
    id_ = _id_explicito(tool_input.get("prompt"))
    inicio = None
    if id_ and _ja_existe(eventos, "invocacao_inicio", id_):
        inicio = next(e for e in eventos if e.get("evento") == "invocacao_inicio" and e.get("invocacao_id") == id_)
    elif not id_:
        inicio = _adotavel(eventos, pai, adotados, role, nota is None)
        id_ = inicio.get("invocacao_id") if inicio else None

    if inicio is None:
        id_ = id_ or "auto-" + re.sub(r"[^A-Za-z0-9]", "", str(entrada.get("tool_use_id") or ""))[-10:] or \
            "auto-%d" % time.time_ns()
        evento = {"evento": "invocacao_inicio", "invocacao_id": id_, "role": role,
                  "a_fazer": (str(tool_input.get("description") or "").strip() or "subagente sem descricao")[:200],
                  "modelo": str(tool_input.get("model") or "herdado"), "familia": "anthropic",
                  "politica": politica.get("politica")}
        if pai:
            evento["pai"] = pai
            mae = next((e for e in eventos if e.get("evento") == "invocacao_inicio"
                        and e.get("invocacao_id") == pai), {})
            for campo in ("plan_id", "task_id"):
                if mae.get(campo):
                    evento[campo] = mae[campo]
        if nota:
            evento["notas"] = nota
        inicio = reg.registar({k: v for k, v in evento.items() if v not in (None, "")})

    _gravar("inv-" + str(entrada.get("tool_use_id") or id_), {
        "invocacao_id": id_, "tool_use_id": entrada.get("tool_use_id"), "pai": pai,
        "tipo": str(tool_input.get("subagent_type") or "general-purpose"), "agent_id": None, "async": False,
        "inicio": inicio.get("ts"), "sessao": entrada.get("session_id"), "visto": time.time()})


def inicio(entrada):
    """Liga o agent_id ao lancamento pendente mais recente do mesmo tipo."""
    agent_id, tipo = entrada.get("agent_id"), entrada.get("agent_type") or "general-purpose"
    if not agent_id:
        return
    pendentes = [i for i in _invocacoes_do_gancho() if not i.get("agent_id") and not i.get("agent_id_provisorio")]
    if not pendentes:
        return
    iguais = [i for i in pendentes if i.get("tipo") == tipo] or pendentes
    escolhido = max(iguais, key=lambda i: i.get("visto") or 0)
    escolhido["agent_id_provisorio"] = agent_id  # so para o pai dos netos; o fecho usa o agentId do pos
    _gravar("inv-" + str(escolhido.get("tool_use_id") or escolhido["invocacao_id"]), escolhido)


def _fechar(inv, resultado, duracao_s=None, notas=None):
    eventos = _ler_eventos()
    id_ = inv.get("invocacao_id")
    if not id_ or _ja_existe(eventos, "invocacao", id_):
        return
    ini = next((e for e in eventos if e.get("evento") == "invocacao_inicio" and e.get("invocacao_id") == id_), {})
    if duracao_s is None:
        comeco = _instante(ini.get("ts"))
        duracao_s = round((_agora() - comeco).total_seconds(), 1) if comeco else None
    evento = {"evento": "invocacao", "invocacao_id": id_, "resultado": resultado}
    for campo in ("plan_id", "task_id", "etapa", "role", "modelo", "familia", "politica"):
        if ini.get(campo):
            evento[campo] = ini[campo]
    if duracao_s is not None and duracao_s >= 0:
        evento["duracao_s"] = float(duracao_s)
    if notas:
        evento["notas"] = notas[:300]
    reg.registar(evento)


def pos(entrada):
    if entrada.get("tool_name") != "Agent":
        return
    inv = _ler("inv-" + str(entrada.get("tool_use_id")))
    if not inv:
        return
    resposta = entrada.get("tool_response")
    resposta = resposta if isinstance(resposta, dict) else {}
    estado = resposta.get("status")
    if resposta.get("agentId"):
        inv["agent_id"] = resposta["agentId"]
    inv["async"] = estado == "async_launched"
    _gravar("inv-" + str(entrada.get("tool_use_id")), inv)
    if inv["async"]:
        return  # corre em segundo plano: o fim regista-se no SubagentStop
    ms = resposta.get("totalDurationMs")
    duracao = ms / 1000.0 if isinstance(ms, (int, float)) and not isinstance(ms, bool) else None
    total = resposta.get("totalTokens")
    nota = "fim registado pelo gancho" + (
        "; totalTokens da app (ultima chamada): %s" % total if isinstance(total, int) else "")
    _fechar(inv, "concluido" if estado in (None, "completed") else str(estado), duracao, nota)


def fim(entrada):
    agent_id = entrada.get("agent_id")
    if not agent_id:
        return
    for inv in _invocacoes_do_gancho():
        if inv.get("async") and inv.get("agent_id") == agent_id:  # o primeiro plano fecha-se no pos
            _fechar(inv, "concluido", None, "fim registado pelo gancho (SubagentStop)")
            return


def _tamanho(caminho):
    try:
        return pathlib.Path(caminho).stat().st_size
    except (OSError, TypeError):
        return 0


def _git_estado():
    """Resumo do `git status --porcelain` (ignora jarvis/), ou None sem git."""
    import hashlib
    import subprocess
    try:
        r = subprocess.run(["git", "-C", str(RAIZ), "status", "--porcelain", "--untracked-files=all"],
                           capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    linhas = [l for l in r.stdout.splitlines() if not l[3:].startswith(b"jarvis/")]
    return hashlib.sha256(b"\n".join(linhas)).hexdigest()


def pedido(entrada):
    _gravar("sessao-" + str(entrada.get("session_id")), {
        "tamanho_no_inicio": _tamanho_eventos(), "recusas": 0,
        "transcript_no_inicio": _tamanho(entrada.get("transcript_path")), "git": _git_estado()})


def _alterou_ficheiros(transcript, desde):
    """Verdadeiro se, desde o inicio do turno (byte `desde` do transcript), houve uma ferramenta que altera ficheiros."""
    try:
        with open(transcript, "rb") as f:
            f.seek(desde or 0)
            linhas = f.read().decode("utf-8", "replace").splitlines()
    except (OSError, TypeError):
        return False
    for linha in linhas:
        try:
            e = json.loads(linha)
        except ValueError:
            continue
        msg = e.get("message") if isinstance(e, dict) else None
        conteudo = msg.get("content") if isinstance(msg, dict) else None
        if e.get("type") == "assistant" and isinstance(conteudo, list):
            for c in conteudo:
                if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") in FERRAMENTAS_QUE_ALTERAM:
                    caminho = str((c.get("input") or {}).get("file_path") or "")
                    if "jarvis" + "/estado" not in caminho.replace("\\", "/"):
                        return True
    return False


def parar(entrada):
    sessao = _ler("sessao-" + str(entrada.get("session_id")))
    if not sessao:
        return  # sessao sem marca de inicio de turno (o gancho foi instalado a meio): nada a comparar
    if _tamanho_eventos() != sessao.get("tamanho_no_inicio"):
        return  # houve pelo menos um evento novo neste turno
    git_mudou = sessao.get("git") is not None and _git_estado() not in (None, sessao.get("git"))
    if not git_mudou and not _alterou_ficheiros(entrada.get("transcript_path"), sessao.get("transcript_no_inicio")):
        return
    sessao["recusas"] = int(sessao.get("recusas") or 0) + 1
    _gravar("sessao-" + str(entrada.get("session_id")), sessao)
    if sessao["recusas"] > MAX_RECUSAS_NO_FIM:
        _saida({"systemMessage": "Jarvis: este turno alterou ficheiros e terminou SEM evento no Jarvis."})
        return
    _saida({"decision": "block", "reason": (
        "Jarvis (obrigatorio): este turno alterou ficheiros e nao escreveu nenhum evento em "
        "jarvis/eventos/eventos.jsonl. Antes de terminar, regista a tarefa com "
        "`python -X utf8 jarvis/registar_evento.py --tipo transicao --plan-id <plano> --task-id <tarefa> "
        "--estado <estado> --etapa <etapa>` (ou plano_tarefa, decisao_humana, conforme o caso). "
        "Se o trabalho foi fora de um plano, usa --plan-id avulso e um task-id curto que o descreva.")})


MOMENTOS = {"pre": pre, "inicio": inicio, "pos": pos, "fim": fim, "pedido": pedido, "parar": parar}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        entrada = json.loads(sys.stdin.read() or "{}")
        MOMENTOS[argv[0]](entrada if isinstance(entrada, dict) else {})
    except Exception:  # o gancho nunca rebenta a sessao: regista o erro e deixa passar
        try:
            ESTADO.mkdir(parents=True, exist_ok=True)
            with open(ESTADO / "erros.log", "a", encoding="utf-8") as f:
                f.write("%s %s\n%s\n" % (_agora().isoformat(), argv, traceback.format_exc()))
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
