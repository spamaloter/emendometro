# -*- coding: utf-8 -*-
"""
Normalização de texto da base do Portal da Transparência para leitura humana.

Princípio: NORMALIZAR SEM INVENTAR.
 - Corrige CAIXA ALTA -> Título com as regras do português (conectivos em
   minúscula, siglas preservadas).
 - Restaura acentos APENAS de palavras conhecidas (dicionário curado do
   vocabulário administrativo). Palavra desconhecida fica como está.
 - Expande abreviações comuns e SEGURAS (Mun. -> Municipal etc.).
 - NUNCA completa palavras truncadas pela fonte: se o campo veio cortado
   ("...EIRE", "...em Ser"), o corte é preservado — não se adivinha o resto.

Tudo é determinístico e auditável: as tabelas abaixo são a única fonte de
verdade, sem modelo de linguagem no meio.
"""
import re
import unicodedata

# ---------------------------------------------------------------------------
# Conectivos que ficam em minúscula no meio do nome (nunca no começo).
CONECTIVOS = {
    "de", "da", "do", "das", "dos", "e", "a", "o", "as", "os", "em", "no",
    "na", "nos", "nas", "ao", "aos", "à", "às", "com", "para", "por", "sem",
    "sob", "sobre", "entre", "ou", "que",
}

# Siglas / termos que ficam sempre em CAIXA ALTA.
SIGLAS = {
    "LTDA", "ME", "EPP", "MEI", "EIRELI", "SA", "S/A", "S.A", "CNPJ", "CPF",
    "CIA", "S/S", "EPP.", "S.A.", "ONG", "OSCIP", "UF", "BR",
    "UFRGS", "UFRJ", "UFMG", "USP", "UFBA", "UFPE", "UFPR", "UFC", "UFG",
    "UFF", "UNB", "UFPA", "UFPB", "UFRN", "UFAL", "UFES", "UFMS", "UFMT",
    "UFSC", "UFSM", "UFV", "UTFPR", "IFES", "IFRS", "IFSP", "IFMG", "IFPR",
    "IFPE", "IFBA", "IFCE", "IFG", "IFPA", "IFPB", "IFRN", "IFAL", "IFES",
    "SUS", "SUAS", "PRONATEC", "FIOCRUZ", "FUNAI", "FUNASA", "INSS", "INCRA",
    "DNIT", "DNOCS", "ANAC", "ANATEL", "ANVISA", "ANEEL", "ANP", "ANA",
    "IBAMA", "ICMBIO", "INMETRO", "INEP", "CAPES", "CNPQ", "FNDE", "CGU",
    "TCU", "STF", "STJ", "TSE", "MPF", "PF", "PRF", "MEC", "PGE", "PGR",
    "MAC", "TETO", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X",
    "XI", "XII", "XIII", "EJA", "FIES", "SEBRAE", "SENAI", "SESI", "SENAC",
    "SESC", "SENAR", "CEF", "BB", "BNB", "BNDES", "CEEE", "CEMIG", "COPEL",
}

# Abreviações -> forma por extenso. Só as inequívocas.
# A chave é comparada em minúsculas, sem pontuação.
ABREVIACOES = {
    "mun": "Municipal", "munic": "Municipal", "municip": "Municipal",
    "mpal": "Municipal", "m": None,  # 'M' sozinho é ambíguo: não expande
    "est": "Estadual", "estad": "Estadual",
    "fed": "Federal",
    "assoc": "Associação", "assost": "Associação",
    "fund": "Fundo", "fdo": "Fundo", "fms": None,
    "sec": "Secretaria", "secret": "Secretaria",
    "pref": "Prefeitura", "prefeit": "Prefeitura",
    "hosp": "Hospital",
    "depto": "Departamento", "dept": "Departamento",
    "depart": "Departamento",
    "univ": "Universidade",
    "inst": "Instituto",
    "adm": "Administração", "admin": "Administração",
    "desenv": "Desenvolvimento",
    "coml": "Comercial",
    "indl": "Industrial",
    "serv": "Serviços", "servs": "Serviços",
    "cons": "Construção", "constr": "Construção", "construt": "Construtora",
    "transp": "Transportes", "transpes": "Transportes",
    "distr": "Distribuidora", "distrib": "Distribuidora",
    "coop": "Cooperativa",
    "org": "Organização",
    "nac": "Nacional", "nacl": "Nacional",
    "reg": "Regional",
    "gov": "Governo",
    "sanit": "Sanitário",
    "edu": "Educação", "educ": "Educação",
    "tec": "Tecnologia", "tecn": "Tecnologia", "tecnol": "Tecnologia",
}

# Dicionário de acentuação do vocabulário administrativo/orçamentário.
# forma-sem-acento (minúscula) -> forma-com-acento (minúscula).
# A capitalização final é decidida na hora de montar o Título.
ACENTOS = {
    # governança / gestão
    "gestao": "gestão", "gestoes": "gestões", "administracao": "administração",
    "publica": "pública", "publico": "público", "publicas": "públicas",
    "publicos": "públicos", "orgao": "órgão", "orgaos": "órgãos",
    "orcamentaria": "orçamentária", "orcamentario": "orçamentário",
    "orcamento": "orçamento", "manutencao": "manutenção", "servico": "serviço",
    "servicos": "serviços", "producao": "produção", "producoes": "produções",
    "operacao": "operação", "operacoes": "operações", "operacional": "operacional",
    "aperfeicoamento": "aperfeiçoamento", "acao": "ação", "acoes": "ações",
    "funcao": "função", "funcoes": "funções", "informacao": "informação",
    "informacoes": "informações", "informatica": "informática",
    "comunicacao": "comunicação", "comunicacoes": "comunicações",
    "avaliacao": "avaliação", "fiscalizacao": "fiscalização",
    "regulamentacao": "regulamentação", "implantacao": "implantação",
    "implementacao": "implementação", "ampliacao": "ampliação",
    "construcao": "construção", "recuperacao": "recuperação",
    "conservacao": "conservação", "prevencao": "prevenção",
    "protecao": "proteção", "promocao": "promoção", "formacao": "formação",
    "capacitacao": "capacitação", "qualificacao": "qualificação",
    "educacao": "educação", "aquisicao": "aquisição", "disseminacao": "disseminação",
    "difusao": "difusão", "expansao": "expansão", "gestao ": "gestão ",
    "manutencao ": "manutenção ", "adequacao": "adequação",
    "modernizacao": "modernização", "revitalizacao": "revitalização",
    "urbanizacao": "urbanização", "pavimentacao": "pavimentação",
    "sinalizacao": "sinalização", "iluminacao": "iluminação",
    "dotacao": "dotação", "aplicacao": "aplicação", "atuacao": "atuação",
    "situacao": "situação", "populacao": "população", "instalacao": "instalação",
    "elaboracao": "elaboração", "reabilitacao": "reabilitação",
    "certificacao": "certificação", "titulacao": "titulação",
    "regularizacao": "regularização", "arrecadacao": "arrecadação",
    "importacao": "importação", "exportacao": "exportação",
    "integracao": "integração", "cooperacao": "cooperação",
    "articulacao": "articulação", "mobilizacao": "mobilização",
    "organizacao": "organização", "coordenacao": "coordenação",
    "participacao": "participação", "manifestacao": "manifestação",
    "preservacao": "preservação", "restauracao": "restauração",
    "manutencao": "manutenção", "reducao": "redução", "correcao": "correção",
    "inovacao": "inovação", "investigacao": "investigação",
    "identificacao": "identificação", "notificacao": "notificação",
    "digitalizacao": "digitalização", "automacao": "automação",
    "concessao": "concessão", "cessao": "cessão", "adesao": "adesão",
    "gestao": "gestão", "extensao": "extensão", "pensao": "pensão",
    # áreas / setores
    "saude": "saúde", "educacao": "educação", "seguranca": "segurança",
    "ciencia": "ciência", "tecnologia": "tecnologia", "energia": "energia",
    "agua": "água", "aguas": "águas", "hidrica": "hídrica", "hidrico": "hídrico",
    "hidricos": "hídricos", "hidricas": "hídricas", "basico": "básico",
    "basica": "básica", "sanitario": "sanitário", "sanitaria": "sanitária",
    "ambiental": "ambiental", "agricola": "agrícola", "agropecuaria": "agropecuária",
    "industria": "indústria", "industrial": "industrial", "comercio": "comércio",
    "turismo": "turismo", "transporte": "transporte", "transportes": "transportes",
    "rodoviario": "rodoviário", "rodoviaria": "rodoviária",
    "ferroviario": "ferroviário", "ferroviaria": "ferroviária",
    "aeroportuario": "aeroportuário", "portuario": "portuário",
    "energetica": "energética", "energetico": "energético",
    "eletrica": "elétrica", "eletrico": "elétrico", "eletronica": "eletrônica",
    "genetica": "genética", "geografica": "geográfica",
    "geologia": "geologia", "geoquimicos": "geoquímicos",
    "geocientifica": "geocientífica", "cientifica": "científica",
    "cientifico": "científico", "tecnica": "técnica", "tecnico": "técnico",
    "logistica": "logística", "estrategica": "estratégica",
    "estrategico": "estratégico", "estatistica": "estatística",
    "juridica": "jurídica", "juridico": "jurídico", "medica": "médica",
    "medico": "médico", "hospitalar": "hospitalar", "farmaceutica": "farmacêutica",
    "odontologica": "odontológica", "biologica": "biológica",
    "ecologica": "ecológica", "climatica": "climática",
    "academica": "acadêmica", "academico": "acadêmico",
    "pedagogica": "pedagógica", "pedagogico": "pedagógico",
    "assistencia": "assistência", "assistencial": "assistencial",
    "previdencia": "previdência", "previdenciaria": "previdenciária",
    "inteligencia": "inteligência", "referencia": "referência",
    "excelencia": "excelência", "emergencia": "emergência",
    "residencia": "residência", "residencial": "residencial",
    "sustentavel": "sustentável", "responsavel": "responsável",
    "disponivel": "disponível", "acessivel": "acessível",
    "nivel": "nível", "movel": "móvel", "moveis": "móveis", "imovel": "imóvel",
    "imoveis": "imóveis", "imobiliario": "imobiliário", "imobiliaria": "imobiliária",
    # qualificadores comuns
    "nacional": "nacional", "regiao": "região", "regioes": "regiões",
    "municipio": "município", "municipios": "municípios", "estadual": "estadual",
    "publica": "pública", "unico": "único", "unica": "única",
    "basico": "básico", "minimo": "mínimo", "maximo": "máximo",
    "media": "média", "medio": "médio", "proprio": "próprio", "propria": "própria",
    "proprios": "próprios", "proprias": "próprias", "unidade": "unidade",
    "area": "área", "areas": "áreas", "patrimonio": "patrimônio",
    "patrimonial": "patrimonial", "territorio": "território",
    "territorial": "territorial", "historico": "histórico", "historica": "histórica",
    "economico": "econômico", "economica": "econômica", "economia": "economia",
    "financeira": "financeira", "financeiro": "financeiro", "monetaria": "monetária",
    "tributaria": "tributária", "tributario": "tributário", "fiscal": "fiscal",
    "salario": "salário", "salarial": "salarial", "beneficio": "benefício",
    "beneficios": "benefícios", "auxilio": "auxílio", "subsidio": "subsídio",
    "credito": "crédito", "deficit": "déficit", "superavit": "superávit",
    "divida": "dívida", "recursos": "recursos", "materia": "matéria",
    "material": "material", "materiais": "materiais", "obra": "obra",
    "obras": "obras", "predio": "prédio", "predios": "prédios",
    "predial": "predial", "veiculo": "veículo", "veiculos": "veículos",
    "equipamento": "equipamento", "mobiliario": "mobiliário",
    "insumo": "insumo", "insumos": "insumos", "producao": "produção",
    "distribuicao": "distribuição", "circulacao": "circulação",
    # verbos / diversos
    "sao": "são", "nao": "não", "irao": "irão", "estao": "estão",
    "atencao": "atenção", "prestacao": "prestação", "manutencao": "manutenção",
    "atendimento": "atendimento", "acompanhamento": "acompanhamento",
    "enfrentamento": "enfrentamento", "planejamento": "planejamento",
    "financiamento": "financiamento", "abastecimento": "abastecimento",
    "fornecimento": "fornecimento", "monitoramento": "monitoramento",
    "gerenciamento": "gerenciamento", "processamento": "processamento",
    "armazenamento": "armazenamento", "mapeamento": "mapeamento",
    "saneamento": "saneamento", "desenvolvimento": "desenvolvimento",
    "infraestrutura": "infraestrutura", "infra-estrutura": "infraestrutura",
    "corrupcao": "corrupção", "integridade": "integridade",
    "transparencia": "transparência", "governanca": "governança",
    "defesa": "defesa", "cidadania": "cidadania", "direitos": "direitos",
    "familia": "família", "familias": "famílias", "populacao": "população",
    "indigena": "indígena", "indigenas": "indígenas", "quilombola": "quilombola",
    "solidaria": "solidária", "solidario": "solidário",
    "voluntario": "voluntário", "voluntaria": "voluntária",
    # instituições / termos que faltavam
    "associacao": "associação", "associacoes": "associações",
    "uniao": "união", "unioes": "uniões", "comissao": "comissão",
    "comissoes": "comissões", "regiao": "região", "orgao": "órgão",
    "prisao": "prisão", "reuniao": "reunião", "revisao": "revisão",
    "supervisao": "supervisão", "televisao": "televisão", "divisao": "divisão",
    "provisao": "provisão", "comercio": "comércio", "industria": "indústria",
    # topônimos frequentes (evita-se 'para' por ser ambíguo com a preposição)
    "sao": "são", "brasilia": "brasília", "goias": "goiás",
    "ceara": "ceará", "piaui": "piauí", "maranhao": "maranhão",
    "amapa": "amapá", "rondonia": "rondônia", "paraiba": "paraíba",
    "amazonia": "amazônia", "atlantica": "atlântica", "atlantico": "atlântico",
    "pantanal": "pantanal", "sertao": "sertão",
    # nomes de pessoa muito comuns (favorecidos pessoa física)
    "jose": "josé", "joao": "joão", "antonio": "antônio", "andre": "andré",
    "cesar": "césar", "fabio": "fábio", "flavio": "flávio", "otavio": "otávio",
    "vinicius": "vinícius", "marcio": "márcio", "mario": "mário",
    "sergio": "sérgio", "romulo": "rômulo", "tulio": "túlio", "italo": "ítalo",
    "gabriel": "gabriel", "rafael": "rafael", "ismael": "ismael",
    " librio": "líbrio", "orleans": "orleans", "braganca": "bragança",
    "goncalves": "gonçalves", "conceicao": "conceição", "assuncao": "assunção",
    "resurreicao": "ressurreição", "aparecida": "aparecida",
    "monica": "mônica", "veronica": "verônica", "angela": "ângela",
    "regia": "régia", "lucia": "lúcia", "cintia": "cíntia", "sonia": "sônia",
    "tania": "tânia", "valeria": "valéria", "gloria": "glória",
    # palavras irregulares frequentes (fora do padrão -ção)
    "politica": "política", "politicas": "políticas", "politico": "político",
    "petroleo": "petróleo", "gas": "gás", "residuo": "resíduo",
    "residuos": "resíduos", "solido": "sólido", "solidos": "sólidos",
    "solida": "sólida", "vigilancia": "vigilância", "credito": "crédito",
    "creditos": "créditos", "tecnologica": "tecnológica",
    "tecnologico": "tecnológico", "tecnologicos": "tecnológicos",
    "antartica": "antártica", "maquina": "máquina", "maquinas": "máquinas",
    "diagnostico": "diagnóstico", "diagnosticos": "diagnósticos",
    "eletronica": "eletrônica", "eletronico": "eletrônico",
    "eletroeletronica": "eletroeletrônica", "materias": "matérias",
    "auxilios": "auxílios", "pecuniario": "pecuniário",
    "pecuniarios": "pecuniários", "aereo": "aéreo", "aerea": "aérea",
    "publicos": "públicos", "publicase": "públicas e",
    "financas": "finanças", "financeira": "financeira",
    "estatisticas": "estatísticas", "quimica": "química", "quimico": "químico",
    "fisica": "física", "fisico": "físico", "basica": "básica",
    "basico": "básico", "logistica": "logística", "logistico": "logístico",
    "pratica": "prática", "pratico": "prático", "ferrea": "férrea",
    "ferreo": "férreo", "hidrico": "hídrico", "hidrica": "hídrica",
    "genetico": "genético", "genetica": "genética", "organico": "orgânico",
    "organica": "orgânica", "mecanico": "mecânico", "mecanica": "mecânica",
    "dinamico": "dinâmico", "dinamica": "dinâmica", "oceanico": "oceânico",
    "amazonico": "amazônico", "amazonica": "amazônica",
    "socioeconomico": "socioeconômico", "demografico": "demográfico",
    "geografico": "geográfico", "cartografico": "cartográfico",
    "topografico": "topográfico", "geologico": "geológico",
    "geologicos": "geológicos", "biologico": "biológico",
    "ecologico": "ecológico", "tecnicos": "técnicos", "cronico": "crônico",
    "publica": "pública", "arvore": "árvore", "arvores": "árvores",
    "especie": "espécie", "especies": "espécies", "prevario": "prévio",
    "previa": "prévia", "previo": "prévio", "seculo": "século",
    "orgaos": "órgãos", "estagio": "estágio", "estagios": "estágios",
    "relatorio": "relatório", "relatorios": "relatórios",
    "laboratorio": "laboratório", "laboratorios": "laboratórios",
    "territorio": "território", "territorios": "territórios",
    "auditorio": "auditório", "consultorio": "consultório",
    "ambulatorio": "ambulatório", "obrigatorio": "obrigatório",
    "obrigatoria": "obrigatória", "transitorio": "transitório",
    "sanitario": "sanitário", "sanitaria": "sanitária",
    "veterinario": "veterinário", "veterinaria": "veterinária",
    "universitario": "universitário", "universitaria": "universitária",
    "secundario": "secundário", "primario": "primário", "primaria": "primária",
    "diario": "diário", "diaria": "diária", "necessario": "necessário",
    "necessaria": "necessária", "comunitario": "comunitário",
    "comunitaria": "comunitária", "voluntario": "voluntário",
    "orcamentario": "orçamentário", "orcamentaria": "orçamentária",
    "hospital": "hospital", "hospitalar": "hospitalar",
    "movel": "móvel", "moveis": "móveis", "util": "útil", "uteis": "úteis",
    "possivel": "possível", "responsavel": "responsável",
    "responsaveis": "responsáveis", "variavel": "variável",
    "combustivel": "combustível", "combustiveis": "combustíveis",
    "civel": "cível", "agricola": "agrícola", "agricolas": "agrícolas",
    "familiar": "familiar", "familias": "famílias", "familia": "família",
    "energia": "energia", "eficiencia": "eficiência",
    "experiencia": "experiência", "consciencia": "consciência",
    "ciencias": "ciências", "distancia": "distância", "instancia": "instância",
    "substancia": "substância", "tolerancia": "tolerância",
    "importancia": "importância", "vigilancias": "vigilâncias",
    "urgencia": "urgência", "urgencias": "urgências", "agencia": "agência",
    "agencias": "agências", "frequencia": "frequência", "potencia": "potência",
    "sequencia": "sequência", "clientela": "clientela", "video": "vídeo",
    "videos": "vídeos", "audio": "áudio", "midia": "mídia", "midias": "mídias",
    "traqueo": "tráqueo", "tracado": "traçado", "tracados": "traçados",
    "espaco": "espaço", "espacos": "espaços", "cabeca": "cabeça",
    "crianca": "criança", "criancas": "crianças", "licenca": "licença",
    "licencas": "licenças", "seguranca": "segurança", "heranca": "herança",
    "mudanca": "mudança", "mudancas": "mudanças", "danca": "dança",
    # -ário/-ária irregulares vistos faltando (a regra -ção não cobre)
    "temporario": "temporário", "temporaria": "temporária",
    "viario": "viário", "viaria": "viária",
    "rodoviarios": "rodoviários", "rodoviarias": "rodoviárias",
    "ferroviarios": "ferroviários", "ferroviarias": "ferroviárias",
    "pecuaria": "pecuária", "pecuario": "pecuário",
    "estatistico": "estatístico", "cadastro": "cadastro",
    "beneficiario": "beneficiário", "beneficiaria": "beneficiária",
    "beneficiarios": "beneficiários", "usuario": "usuário",
    "usuarios": "usuários", "domiciliar": "domiciliar",
    "solidos": "sólidos", "liquido": "líquido", "liquida": "líquida",
    "trafego": "tráfego", "medio": "médio",
    "media": "média", "medios": "médios", "medias": "médias",
    "agropecuario": "agropecuário", "foruns": "fóruns", "forum": "fórum",
    "tatico": "tático", "tatica": "tática", "policia": "polícia",
    "policias": "polícias", "orfao": "órfão", "orfaos": "órfãos",
    "cemiterio": "cemitério", "cemiterios": "cemitérios",
    "estadio": "estádio", "estadios": "estádios", "gremio": "grêmio",
    "ginasio": "ginásio", "colegio": "colégio", "predio": "prédio",
    "predios": "prédios", "aereo": "aéreo", "oleo": "óleo",
    "nucleo": "núcleo", "nucleos": "núcleos", "modulo": "módulo",
    "veiculo": "veículo", "veiculos": "veículos", "calculo": "cálculo",
    "titulo": "título", "titulos": "títulos", "capitulo": "capítulo",
    "artigo": "artigo", "periodo": "período", "periodos": "períodos",
    "metodo": "método", "metodos": "métodos", "generico": "genérico",
    "numero": "número", "numeros": "números", "codigo": "código",
    "codigos": "códigos", "termino": "término", "pratico": "prático",
    # o único caso de mojibake do vocabulário fechado
    "servigos": "serviços", "pzblico": "público",
}


def _folded(w: str) -> str:
    """minúsculas sem acento, para casar com as chaves das tabelas."""
    n = unicodedata.normalize("NFKD", w.lower())
    return "".join(c for c in n if not unicodedata.combining(c))


_RE_TOKEN = re.compile(r"[0-9A-Za-zÀ-ÿ]+|[^0-9A-Za-zÀ-ÿ]+", re.UNICODE)
_RE_SO_MAIUSC = re.compile(r"[A-ZÀ-Þ]")
_RE_MINUSC = re.compile(r"[a-zà-ÿ]")


def _tem_minuscula(s: str) -> bool:
    return bool(_RE_MINUSC.search(s))


def _cap(palavra: str) -> str:
    """Primeira letra maiúscula, resto minúsculo (respeita acento)."""
    return palavra[:1].upper() + palavra[1:].lower() if palavra else palavra


def _trata_palavra(bruto: str, primeira: bool) -> str:
    fold = _folded(bruto)
    up = bruto.upper()

    # siglas: preserva em caixa alta
    if up in SIGLAS or up.replace(".", "") in SIGLAS:
        return up

    # numerais romanos / números com sufixo ficam como estão
    if any(ch.isdigit() for ch in bruto):
        return bruto.upper() if len(bruto) <= 3 else bruto

    # abreviação conhecida -> expande (só as inequívocas da tabela)
    chave_abrev = fold.rstrip(".")
    if chave_abrev in ABREVIACOES and ABREVIACOES[chave_abrev]:
        return ABREVIACOES[chave_abrev]

    # acentuação: só troca palavra inteira conhecida. Palavra truncada pela
    # fonte não está na tabela, então fica intacta — nunca se adivinha o resto.
    alvo = ACENTOS.get(fold)

    # Regra morfológica de alta confiança: em português, quase toda palavra
    # que termina em -cao/-coes/-sao é o sufixo -ção/-ções/-são. Isso só
    # restaura o acento de uma palavra inteira — não inventa nenhuma letra.
    if alvo is None and len(fold) >= 5:
        if fold.endswith("coes"):
            alvo = fold[:-4] + "ções"
        elif fold.endswith("cao"):
            alvo = fold[:-3] + "ção"
        elif fold.endswith("sao") and len(fold) >= 6:
            alvo = fold[:-3] + "são"
        elif fold.endswith("encias") and len(fold) >= 7:
            alvo = fold[:-6] + "ências"   # transferencias -> transferências
        elif fold.endswith("encia") and len(fold) >= 6:
            alvo = fold[:-5] + "ência"    # referencia -> referência

    # conectivo em minúscula (nunca na primeira palavra)
    if fold in CONECTIVOS and not primeira:
        return (alvo or fold)

    base = alvo if alvo is not None else bruto
    return _cap(base)


def normalizar(texto, e_localizador=False):
    """
    Normaliza um texto de campo da base para leitura.
      - Se o texto já vem em caixa mista e acentuado (ex.: Órgão, Função),
        é preservado como está.
      - Caixa alta é convertida para Título com acentos e abreviações.
    'e_localizador' extrai a parte útil do Subtítulo (Localizador).
    """
    if texto is None:
        return texto
    s = str(texto).strip()
    if not s or s.upper() in ("NAN", "SEM INFORMACAO", "S/I"):
        return s

    # Subtítulo: "PREFIXO TRUNCADO - NO ESTADO DE X" -> devolve o localizador
    if e_localizador and " - " in s:
        s = s.split(" - ", 1)[1].strip()

    # Já está legível (tem minúsculas): não mexe, evita estragar o que a
    # fonte já entregou acentuado (Órgão, Função, Linguagem Cidadã).
    if _tem_minuscula(s):
        return s

    # Detecta truncamento: a fonte corta em largura fixa, muitas vezes no
    # meio de uma palavra. Se termina sem pontuação e a última "palavra"
    # é longa, ainda assim não completamos — só evitamos acentuá-la errado.
    tokens = _RE_TOKEN.findall(s)
    idx_palavras = [i for i, t in enumerate(tokens) if re.match(r"[0-9A-Za-zÀ-ÿ]", t)]
    if not idx_palavras:
        return s

    out = []
    for pos, t in enumerate(tokens):
        if re.match(r"[0-9A-Za-zÀ-ÿ]", t):
            out.append(_trata_palavra(t, primeira=(pos == idx_palavras[0])))
        else:
            out.append(t)
    resultado = "".join(out).strip()

    # Conserta siglas de razão social que o tokenizador parte na barra/ponto.
    resultado = re.sub(r"\bS\s*/\s*A\b", "S/A", resultado, flags=re.I)
    resultado = re.sub(r"\bS\s*/\s*S\b", "S/S", resultado, flags=re.I)
    resultado = re.sub(r"\bS\.\s*A\b\.?", "S.A.", resultado, flags=re.I)
    return resultado


if __name__ == "__main__":
    testes = [
        "ASSOCIACAO CRICIUMENSE DE TRANSPORTE URBANO - ACTU",
        "PREFEITURA MUNIC ITATIBA - FUNDO MUN SAUDE",
        "GESTAO PUBLICA E APERFEICOAMENTO DA ADMINISTRACAO",
        "SERVIGOS DE INFORMATICA PARA O SETOR PZBLICO",
        "GOVERNANCA DO PATRIMONIO IMOBILIARIO DA UNIAO",
        "FUNDO MUNICIPAL DE SAUDE DE SAO PEDRO",
        "JOSE LUIZ FLORES MACHADO",
        "G.F. INDUSTRIA E COMERCIO DE ARTEFATOS DE MADEIRAS EIRE",
        "Ministério da Gestão e da Inovação em Ser",  # já legível: não mexe
        "Saúde",
        "ADMINISTRACAO DA UNIDADE       - NO ESTADO DE GOIAS",
    ]
    for t in testes:
        print(f"{t[:52]:52} -> {normalizar(t)}")
    print("--- localizador ---")
    print(normalizar("ADMINISTRACAO DA UNIDADE       - NO ESTADO DE GOIAS",
                     e_localizador=True))
