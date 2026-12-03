"""Classificação automática de itens de compra por regras fixas (sem IA, sempre o mesmo resultado).

Cada regra diz o GRUPO do item (o que ele é: chapas, fixadores, rolamentos…) e a CATEGORIA de custo
(a mesma do budget de compras). A primeira regra cujo padrão aparece na descrição vence, por isso a
ordem importa: as mais específicas vêm antes ("cartucho de tinta" é escritório, não pintura;
"disco de corte … aço carbono" é consumível, não aço).

CONTEXTO: itens de apoio (EPI, ferramentas, consumíveis, copa) vão para "montagem – despesas de campo"
quando o projeto do Omie é de montagem, e para "fabricação" nos demais.

Regra sem categoria (None) só dá o grupo: o item continua "a classificar" (ex.: serviços de terceiros).
Funções puras: sem Django e sem banco. Testes em dominio/tests.py.
"""
from __future__ import annotations

import re
import unicodedata

ACO, USINAGEM, COMPONENTES, PINTURA, ELETRICA = "aco", "usinagem", "componentes", "pintura", "eletrica"
FABRICACAO, ENGENHARIA, MONTAGEM_DESPESAS = "fabricacao", "engenharia", "montagem_despesas"
ICAMENTO, LOCACOES, FRETE, OUTROS = "icamento", "locacoes", "frete", "outros"
CONTEXTO = "contexto"

# (grupo, categoria, padrões) — em ordem de prioridade
REGRAS = [
    ("Serviço de usinagem", USINAGEM, [r"\businagem\b", r"\businad"]),
    ("Frete", FRETE, [r"\bfretes?\b", r"transporte de carga"]),
    ("Levantamento e projeto", ENGENHARIA, [r"escaneamento", r"\bmodelagem\b", r"topografi", r"\bdetalhamento\b",
                                            r"calculo estrutural", r"\bart\b", r"data ?book", r"\bprojeto\b"]),
    ("Hospedagem e alojamento", MONTAGEM_DESPESAS, [r"aluguel de imove", r"hospedagem", r"\bhotel", r"alojamento"]),
    ("Içamento", ICAMENTO, [r"guindaste", r"\bmunck\b", r"icamento", r"cinta de elevac", r"\besticador",
                            r"\bmanilha", r"\bcabo de aco\b(?!.*clips)", r"\bmoitao", r"\btalha\b"]),
    ("Locação de equipamentos", LOCACOES, [r"aluguel (de )?maquina", r"aluguel de equipamento", r"\blocacao",
                                           r"\bandaime", r"plataforma elevat", r"\bpta\b"]),
    ("Plásticos técnicos e revestimentos", COMPONENTES, [r"\bpead\b", r"\buhmw", r"\btivar", r"\bnylon\b",
                                                          r"poliuretano", r"poliacetal", r"\bteflon", r"\bceramic",
                                                          r"\brevestimento"]),
    ("Rolamentos, mancais e buchas", COMPONENTES, [r"\brolamento", r"\bmanca(l|is)\b", r"bucha de fixac", r"sitlock",
                                                    r"\bretentor", r"anel de fixac"]),
    ("Pisos, grades e guarda-corpos", COMPONENTES, [r"grade de (piso|protecao)", r"guarda[ -]?corpo", r"\bdegrau",
                                                     r"pultrudad", r"\bpiso\b"]),
    ("Fixadores", COMPONENTES, [r"\bparafuso", r"\bporcas?\b", r"\barruela", r"contra ?pino", r"\brebite",
                                r"\bchumbador", r"barra roscada", r"\bprisioneiro", r"elementos? de fixac",
                                r"\bfixador"]),
    ("Material elétrico", ELETRICA, [r"\bcabo (flex|pp|eletric|de controle|\d)", r"\btomada", r"\bplug\b",
                                     r"\bdisjuntor", r"\bcontator", r"\bfusivel", r"prensa ?cabo", r"\beletroduto",
                                     r"\bpainel\b", r"\bclp\b", r"\bsensor", r"\binversor", r"\brele\b",
                                     r"\bluminaria", r"\blampada", r"fita isolante", r"\bconector", r"\d ?p ?\+ ?t\b",
                                     r"\bhellermann", r"abracadeira (de )?nylon", r"\blanterna"]),
    ("Motores e redutores", COMPONENTES, [r"\bmotor", r"\bredutor", r"motovibrador", r"\bacoplamento"]),
    ("Correias, polias e transmissão", COMPONENTES, [r"\bcorreia", r"\bpolia", r"\bcorrente\b", r"\bengrenage",
                                                      r"\bpinhao", r"\bcanecas?\b", r"\btambor", r"\bfuso\b"]),
    ("Pneumática e hidráulica", COMPONENTES, [r"\bcilindro", r"\bvalvula", r"pneumat", r"hidraul", r"\bmangueira",
                                              r"engate rapido", r"\bbobina\b", r"\bsolenoide"]),
    ("Vedações e borrachas", COMPONENTES, [r"\bvedac", r"\bisolador .*borracha", r"\bborracha\b", r"\bo-?ring",
                                           r"\bgaxeta", r"\bjunta\b"]),
    ("Telas e peneiramento", COMPONENTES, [r"\btelas?\b", r"\bpeneira", r"\bcoxim"]),
    ("EPI e uniformes", CONTEXTO, [r"\bluvas?\b", r"\bbotas?\b", r"\bbotina", r"\bcapacete", r"\boculos",
                                   r"\bmascara", r"protetor (facial|auricular)", r"\buniforme", r"\bcamisa",
                                   r"\bcalca\b", r"\bcolete", r"\btouca", r"\bavental", r"\bperneira",
                                   r"cinto de seguranc", r"\btalabarte", r"\bvisor\b", r"\bepi\b"]),
    ("Consumíveis de solda e corte", CONTEXTO, [r"disco de (corte|desbaste|lixa|flap)", r"\beletrodo",
                                                r"\barame (de solda|mig|tubular)", r"\btocha", r"\bbico de",
                                                r"\bbocal", r"\bplasma", r"stargold", r"\boxigenio", r"\bargonio",
                                                r"acetileno", r"\bgas\b", r"\blixa", r"\bvareta", r"hypertherm",
                                                r"\bestopa", r"\bgiz\b", r"\bcola\b", r"\bprego", r"\btig\b",
                                                r"antirespingo", r"fita dupla face"]),
    ("Ferramentas e máquinas", CONTEXTO, [r"\btrena", r"\bchave (de|combinada|allen|fenda|estrela)", r"\balicate",
                                          r"\bmartelo", r"esmerilhadeira", r"\bfuradeira", r"maquina de solda",
                                          r"\bserra\b", r"\blima\b", r"\bmandril", r"\bbroca", r"\briscador",
                                          r"\besquadro", r"\bsoquete", r"\bestilete", r"\bferramenta", r"\bextintor",
                                          r"\bcadeado", r"grampo terra", r"carvao para", r"\bbits?\b", r"talhadeira",
                                          r"micrometro", r"\bpaquimetro", r"haste adaptadora", r"jogo de chave",
                                          r"\bpastilha", r"\bbedame", r"\brebolo", r"pedra para retificar",
                                          r"rebitadeira", r"cintadeira", r"vira macho", r"\bmacho\b", r"\bponteira",
                                          r"abafa chamas"]),
    ("Lubrificantes e combustível", CONTEXTO, [r"\boleo\b", r"\bgraxa", r"lubrificante", r"desengripante",
                                               r"\bdiesel", r"gasolina", r"combustivel", r"\bselante"]),
    ("Copa e limpeza", CONTEXTO, [r"\bcafe\b", r"\bacucar", r"\bcha\b", r"\badocante", r"\bcopos?\b",
                                  r"\bdetergente", r"papel (higienico|toalha)", r"\bvassoura", r"\blimpador",
                                  r"agua sanitaria", r"\bsabao", r"\besponja", r"saco plastico", r"desinfetante",
                                  r"aerossol", r"lustra moveis", r"\bcerquite"]),
    ("Escritório e informática", OUTROS, [r"\bcartucho", r"\bcaneta", r"\bmarcador", r"\benvelope", r"\bpilhas?\b",
                                          r"\borganizador", r"papel a4", r"\bnotebook", r"\bcomputador",
                                          r"\bmonitor\b", r"\bsoftware", r"\bimpressora", r"\bcadeiras?\b", r"triturador de papel",
                                          r"\bmesas?\b"]),
    ("Tintas e pintura", PINTURA, [r"\btintas?\b", r"\bprimer\b", r"\besmalte\b", r"\bthinner\b", r"jateamento",
                                   r"\bpintura\b", r"\bdiluente", r"\bpincel", r"rolo de la"]),
    ("Chapas", ACO, [r"\bchapas?\b"]),
    ("Cantoneiras", ACO, [r"\bcantoneira(?!.*fibra)"]),
    ("Barras", ACO, [r"\bbarra (redonda|chata|quadrada|sextavada)"]),
    ("Tubos e conexões", ACO, [r"^tubo\b", r"\bcurva .*tubo", r"\bflange", r"asme b16"]),
    ("Perfis e vigas", ACO, [r"^perfil\b", r"\bviga\b"]),
    ("Aço – outros", ACO, [r"\bastm a(36|572)\b", r"\baisi 10\d\d\b", r"\bsae 10\d\d\b"]),
    ("Embalagens", OUTROS, [r"big ?bag", r"\bembalage", r"\bpallet", r"fita de aco"]),
    ("Componentes diversos", COMPONENTES, [r"\bvolante\b", r"\bclips", r"\bfecho\b", r"\bdobradica", r"\bpuxador",
                                           r"\brodas?\b", r"\bmolas?\b"]),
    ("Serviços de terceiros", None, [r"servicos? de terceiros", r"\bservicos?\b"]),
]
_COMPILADAS = [(g, c, [re.compile(p) for p in ps]) for g, c, ps in REGRAS]


def normalizar(texto) -> str:
    texto = unicodedata.normalize("NFKD", str(texto or ""))
    texto = "".join(ch for ch in texto if not unicodedata.combining(ch)).lower()
    return re.sub(r"\s+", " ", texto).strip()


def categoria_de_contexto(projeto: str) -> str:
    return MONTAGEM_DESPESAS if "montag" in normalizar(projeto) else FABRICACAO


def por_regra(descricao: str, projeto: str = "") -> tuple[str | None, str] | None:
    """(categoria ou None, grupo) da primeira regra que casa com a descrição; None se nenhuma casa."""
    texto = normalizar(descricao)
    if not texto:
        return None
    for grupo, categoria, padroes in _COMPILADAS:
        if any(p.search(texto) for p in padroes):
            return (categoria_de_contexto(projeto) if categoria == CONTEXTO else categoria), grupo
    return None


def grupo_do_budget(descricao: str, categoria: str) -> str:
    """Grupo de uma linha do budget pelas mesmas regras das compras, só quando a regra é da mesma categoria
    da linha (ex.: "MOTOR 20 CV" em Componentes → Motores e redutores; o aço de um "ELEVADOR DE CANECA
    CORREIA" não vira "Correias"). Vazio = budget não detalhado por grupo."""
    texto = normalizar(descricao)
    if not texto:
        return ""
    for grupo, cat, padroes in _COMPILADAS:
        if any(p.search(texto) for p in padroes):
            mesma = cat == categoria or (cat == CONTEXTO and categoria in (FABRICACAO, MONTAGEM_DESPESAS))
            return grupo if mesma else ""
    return ""
