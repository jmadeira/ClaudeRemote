"""Registador de eventos do Jarvis (tarefa D0).

Acrescenta UMA linha JSON a `jarvis/eventos/eventos.jsonl`. So insercoes: o ficheiro e aberto em modo
de acrescento e nunca e reescrito nem truncado. O registador valida contra a politica
(`documentation/jarvis/politica-p-001.json`) mas nao calcula nada: `violacao_familia` e
`same_family_fallback` vem do chamador.

Uso:
    python jarvis/registar_evento.py --tipo transicao --task-id T1 --estado em_curso --etapa implementacao
"""
import argparse
import datetime
import json
import math
import pathlib
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[1]
POLITICA = RAIZ / "documentation" / "jarvis" / "politica-p-001.json"
EVENTOS = RAIZ / "jarvis" / "eventos" / "eventos.jsonl"
PARAR = RAIZ / "jarvis" / "PARAR"

NIVEIS_DE_RISCO = ("baixo", "medio", "alto")
CAMPOS_INTEIROS = ("tentativa_total", "retrabalho_n", "tokens_entrada", "tokens_cache", "tokens_saida")
CAMPOS_REAIS = ("custo_eur", "duracao_s", "minutos_humanos")
CAMPOS_BOOLEANOS = ("violacao_familia", "same_family_fallback")
# campos sem os quais um invocacao_inicio nao serve a arvore de agentes do dashboard (contrato C-AGENTES)
CAMPOS_DO_INICIO = ("invocacao_id", "role", "a_fazer")
TIPOS_QUE_A_PARAGEM_TRAVA = ("invocacao", "invocacao_inicio")


class ErroEvento(ValueError):
    """Evento invalido ou registo recusado; nada foi escrito."""


def carregar_politica(caminho=None):
    caminho = pathlib.Path(caminho or POLITICA)
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError) as erro:
        raise ErroEvento(f"politica ilegivel em {caminho}: {erro}")


def _um_de(nome, valor, validos):
    try:
        valido = valor in validos
    except TypeError:  # valor nao hashable (lista, dicionario): nunca e um dos validos
        valido = False
    if not valido:
        raise ErroEvento(f"{nome} invalido: {valor!r}; validos: {', '.join(sorted(map(str, validos)))}")


def _numero(valor):
    """Numero finito (int ou float, nunca bool): inf e nan nao se escrevem (o JSON sairia invalido)."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return False
    try:
        return math.isfinite(valor)
    except OverflowError:  # inteiro grande demais para um float
        return False


def validar(evento, politica):
    """Levanta ErroEvento se o evento nao cumprir a politica."""
    if not isinstance(evento, dict):
        raise ErroEvento("o evento tem de ser um objeto (dict)")
    cfg = politica["eventos"]
    desconhecidos = sorted(set(evento) - set(cfg["campos"]))
    if desconhecidos:
        raise ErroEvento(f"campos desconhecidos: {', '.join(map(str, desconhecidos))}")
    if "evento" not in evento:
        raise ErroEvento("falta o campo 'evento' (o tipo de evento)")
    _um_de("evento", evento["evento"], cfg["tipos_de_evento"])
    if "estado" in evento:
        _um_de("estado", evento["estado"], politica["estados_da_tarefa"])
    if "etapa" in evento:
        _um_de("etapa", evento["etapa"], politica["etapas"])
    if "role" in evento:
        _um_de("role", evento["role"], set(politica["roles"]) | {"tester_volta_3"})
    if "risco" in evento:
        _um_de("risco", evento["risco"], politica.get("niveis_de_risco", NIVEIS_DE_RISCO))
    for campo in CAMPOS_INTEIROS:
        if campo in evento and not (isinstance(evento[campo], int) and not isinstance(evento[campo], bool)
                                    and evento[campo] >= 0):
            raise ErroEvento(f"{campo} tem de ser um inteiro >= 0: {evento[campo]!r}")
    for campo in CAMPOS_REAIS:
        if campo in evento and not (_numero(evento[campo]) and evento[campo] >= 0):
            raise ErroEvento(f"{campo} tem de ser um numero >= 0: {evento[campo]!r}")
    for campo in CAMPOS_BOOLEANOS:
        if campo in evento and not isinstance(evento[campo], bool):
            raise ErroEvento(f"{campo} tem de ser true ou false: {evento[campo]!r}")
    if evento["evento"] == "invocacao_inicio":
        em_falta = [c for c in CAMPOS_DO_INICIO
                    if not (isinstance(evento.get(c), str) and evento[c].strip())]
        if em_falta:
            raise ErroEvento(f"um invocacao_inicio exige {', '.join(CAMPOS_DO_INICIO)}; em falta ou vazios: "
                             f"{', '.join(em_falta)}")
    if "ts" in evento:
        try:
            datetime.datetime.fromisoformat(str(evento["ts"]).replace("Z", "+00:00"))
        except ValueError:
            raise ErroEvento(f"ts nao e ISO 8601: {evento['ts']!r}")


def _agora():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _fecha_invocacao_em_curso(evento):
    """Com a paragem ativa, so um evento 'invocacao' com invocacao_id nao vazio passa: e o fecho de uma
    invocacao que ja estava em curso. 'invocacao_inicio' e 'invocacao' sem id continuam recusados."""
    id_ = evento.get("invocacao_id")
    return evento["evento"] == "invocacao" and isinstance(id_, str) and bool(id_.strip())


def registar(evento, ficheiro=None, politica=None, parar=None):
    """Valida e acrescenta uma linha. Devolve o evento gravado (com `ts`)."""
    politica_lida = carregar_politica(politica) if not isinstance(politica, dict) else politica
    validar(evento, politica_lida)
    ficheiro = pathlib.Path(ficheiro or EVENTOS)
    parar = pathlib.Path(parar or PARAR)
    if evento["evento"] in TIPOS_QUE_A_PARAGEM_TRAVA and parar.exists() and not _fecha_invocacao_em_curso(evento):
        raise ErroEvento(f"paragem global ativa ({parar}): nenhuma invocacao nova; nada foi escrito")
    gravado = dict(evento)
    gravado.setdefault("ts", _agora())
    linha = (json.dumps(gravado, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    ficheiro.parent.mkdir(parents=True, exist_ok=True)
    with open(ficheiro, "a+b") as f:  # modo de acrescento: escreve sempre no fim
        f.seek(0, 2)
        if f.tell() > 0:
            f.seek(-1, 2)
            if f.read(1) != b"\n":  # ultima linha truncada: fecha-a, para a nossa nao colar
                linha = b"\n" + linha
        f.write(linha)  # um unico write por linha
    return gravado


def _converter(campo, texto):
    """Converte o texto da CLI para o tipo do campo; erro claro se nao der."""
    try:
        if campo in CAMPOS_INTEIROS:
            return int(texto)
        if campo in CAMPOS_REAIS:
            return float(texto)
    except ValueError:
        raise ErroEvento(f"{campo} tem de ser numerico: {texto!r}")
    if campo in CAMPOS_BOOLEANOS:
        if texto not in ("true", "false"):
            raise ErroEvento(f"{campo} tem de ser true ou false: {texto!r}")
        return texto == "true"
    return texto


def _parser(campos):
    p = argparse.ArgumentParser(description="Acrescenta um evento a jarvis/eventos/eventos.jsonl")
    p.add_argument("--tipo", required=True, help="tipo de evento (campo 'evento')")
    for campo in campos:
        if campo != "evento":
            p.add_argument("--" + campo.replace("_", "-"), dest=campo, default=None)
    p.add_argument("--ficheiro", dest="_ficheiro", default=None, help="eventos.jsonl alternativo (testes)")
    p.add_argument("--politica-ficheiro", dest="_politica", default=None, help="politica alternativa (testes)")
    p.add_argument("--parar-ficheiro", dest="_parar", default=None, help="ficheiro PARAR alternativo (testes)")
    return p


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    caminho_politica = None
    if "--politica-ficheiro" in args and args.index("--politica-ficheiro") + 1 < len(args):
        caminho_politica = args[args.index("--politica-ficheiro") + 1]
    try:
        politica = carregar_politica(caminho_politica)
        # o parser conhece so os campos da politica: um campo desconhecido e recusado pelo argparse
        ns, extra = _parser(politica["eventos"]["campos"]).parse_known_args(args)
        if extra:
            raise ErroEvento(f"argumentos desconhecidos: {' '.join(extra)}")
        evento = {"evento": ns.tipo}
        for chave, valor in vars(ns).items():
            if not chave.startswith("_") and chave != "tipo" and valor is not None:
                evento[chave] = _converter(chave, valor)
        gravado = registar(evento, ns._ficheiro, politica, ns._parar)
    except ErroEvento as erro:
        print(f"erro: {erro}", file=sys.stderr)
        return 1
    print(json.dumps(gravado, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
