"""Formatos, qualidades, duracoes e modelos de roteiro.

O Wan 2.2 5B trabalha em multiplos de 32 px e gera 24 quadros por segundo.
O numero de quadros precisa ser 4k + 1.
"""

from __future__ import annotations

FPS = 24

# largura x altura por formato e qualidade
RESOLUCOES: dict[str, dict[str, tuple[int, int]]] = {
    "rascunho": {"16:9": (640, 352), "9:16": (352, 640), "1:1": (480, 480)},
    "padrao": {"16:9": (960, 544), "9:16": (544, 960), "1:1": (704, 704)},
    "maxima": {"16:9": (1280, 704), "9:16": (704, 1280), "1:1": (960, 960)},
}

QUALIDADES = {
    "rascunho": {"nome": "Rascunho", "passos": 20, "dica": "Mais rápido, pra testar a ideia"},
    "padrao": {"nome": "Padrão", "passos": 20, "dica": "Equilíbrio entre tempo e nitidez"},
    "maxima": {"nome": "Máxima (720p)", "passos": 25, "dica": "Resolução nativa do modelo, bem mais lento"},
}

DURACOES = {2: 49, 3: 73, 5: 121}  # segundos -> quadros

NEGATIVO_PADRAO = (
    "blurry, low quality, worst quality, jpeg artifacts, static frame, frozen, "
    "deformed face, distorted face, extra fingers, bad hands, deformed limbs, "
    "watermark, text, subtitles, flickering, morphing, duplicate person"
)

# Partes do roteiro. O texto vai em ingles porque o modelo entende melhor;
# a interface mostra o rotulo em portugues.
TEMAS = [
    {
        "id": "feitico",
        "rotulo": "Feitiço verde",
        "prompt": (
            "the person stares into the camera, glowing green magical smoke rises from the ground "
            "and swirls around them, they raise a wand and cast a spell, bright green lightning "
            "bursts from the wand tip with sparks and particles, robes and hair blowing in the wind"
        ),
    },
    {
        "id": "fogo",
        "rotulo": "Mãos de fogo",
        "prompt": (
            "the person looks into the camera with intensity, flames ignite in their open palms, "
            "fire swirls around their arms, embers float in the air, warm light flickers on the face"
        ),
    },
    {
        "id": "cyberpunk",
        "rotulo": "Cyberpunk neon",
        "prompt": (
            "neon pink and cyan lights flicker across the scene, holographic glitches pass over the "
            "person, they turn their head slowly toward the camera, rain falls, reflections shimmer"
        ),
    },
    {
        "id": "vento",
        "rotulo": "Vento e pétalas",
        "prompt": (
            "a gentle wind blows through the hair and clothes, flower petals drift through the air, "
            "the person smiles softly and looks at the camera, soft sunlight"
        ),
    },
    {
        "id": "gelo",
        "rotulo": "Rainha do gelo",
        "prompt": (
            "frost spreads across the ground, snowflakes swirl around the person, they lift one hand "
            "and an icy blue glow forms, breath visible in the cold air, hair moves in the cold wind"
        ),
    },
    {
        "id": "sutil",
        "rotulo": "Retrato vivo (sutil)",
        "prompt": (
            "the person blinks naturally, breathes, makes small natural head movements and a slight "
            "smile, hair moves slightly, realistic subtle motion"
        ),
    },
]

CAMERAS = [
    {"id": "fixa", "rotulo": "Câmera parada", "prompt": "static camera, locked-off shot"},
    {"id": "aproxima", "rotulo": "Aproximação lenta", "prompt": "slow cinematic push-in toward the face"},
    {"id": "afasta", "rotulo": "Afastamento lento", "prompt": "slow dolly out revealing the scene"},
    {"id": "orbita", "rotulo": "Órbita", "prompt": "camera slowly orbits around the person"},
    {"id": "mao", "rotulo": "Câmera na mão", "prompt": "handheld camera, subtle natural shake"},
]

ESTILOS = [
    {"id": "cinema", "rotulo": "Cinema", "prompt": "cinematic lighting, film look, shallow depth of field, high detail"},
    {"id": "real", "rotulo": "Realista", "prompt": "photorealistic, natural lighting, high detail"},
    {"id": "epico", "rotulo": "Épico", "prompt": "epic dramatic lighting, volumetric light, high contrast, high detail"},
]


def resolucao(qualidade: str, formato: str) -> tuple[int, int]:
    return RESOLUCOES[qualidade][formato]


def catalogo() -> dict:
    """O que a interface pode mostrar, so com opcoes que o motor suporta."""
    return {
        "formatos": ["16:9", "9:16", "1:1"],
        "qualidades": [{"id": k, **v} for k, v in QUALIDADES.items()],
        "duracoes": list(DURACOES.keys()),
        "resolucoes": {q: {f: list(r) for f, r in v.items()} for q, v in RESOLUCOES.items()},
        "fps": FPS,
        "negativo_padrao": NEGATIVO_PADRAO,
        "temas": TEMAS,
        "cameras": CAMERAS,
        "estilos": ESTILOS,
    }
