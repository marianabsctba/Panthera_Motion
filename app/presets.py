"""Formatos, qualidades, duracoes e modelos de roteiro.

O Wan 2.2 5B trabalha em multiplos de 32 px e gera 24 quadros por segundo.
O numero de quadros precisa ser 4k + 1.
"""

from __future__ import annotations

FPS = 24

# largura x altura por formato e qualidade.
# Abaixo de ~960 px no lado maior o modelo desmancha (manchas e listras); medido na RTX 4050.
RESOLUCOES: dict[str, dict[str, tuple[int, int]]] = {
    "rapida": {"16:9": (960, 544), "9:16": (544, 960), "1:1": (736, 736)},
    "maxima": {"16:9": (1280, 704), "9:16": (704, 1280), "1:1": (960, 960)},
}

QUALIDADES = {
    "rapida": {"nome": "Rápida (960 px)", "passos": 20, "dica": "Cerca de metade do tempo da máxima. Boa pra achar a semente."},
    "maxima": {"nome": "Máxima (1280 px)", "passos": 25, "dica": "Resolução nativa do modelo, mais nítida e mais lenta."},
}

DURACOES = {2: 49, 3: 73, 5: 121}  # segundos -> quadros

NEGATIVO_PADRAO = (
    "blurry, low quality, worst quality, jpeg artifacts, static frame, frozen, "
    "deformed face, distorted face, extra fingers, bad hands, deformed limbs, "
    "watermark, text, subtitles, flickering, morphing, duplicate person, "
    "overexposed, whiteout, screen filled with light, face covered by effects"
)

# Partes do roteiro. O texto vai em ingles porque o modelo entende melhor;
# a interface mostra o rotulo em portugues.
# Cada tema tem dois tempos: "prompt" prepara a cena e "continuacao" e o climax,
# sugerido no Continuar cena. Acao demais num clipe so faz o efeito engolir a tela.
TEMAS = [
    {
        "id": "feitico",
        "rotulo": "Feitiço verde",
        "prompt": (
            "the person stares into the camera, faint glowing green magical smoke slowly rises from the "
            "ground and swirls around their legs, their eyes begin to glow softly green, hair and robes "
            "move gently in the wind, the face stays clearly visible"
        ),
        "continuacao": (
            "the person raises a wand and points it to the side of the frame, a thin bright green lightning "
            "bolt shoots from the wand tip toward the edge of the frame, sparks and green smoke around them, "
            "their face stays clearly visible with a fierce expression"
        ),
    },
    {
        "id": "fogo",
        "rotulo": "Mãos de fogo",
        "prompt": (
            "the person looks into the camera with intensity, small flames flicker to life in their open "
            "palms, warm orange light dances on the face, a few embers float in the air"
        ),
        "continuacao": (
            "the flames in the person's hands grow and swirl around their arms, embers rise into the air, "
            "the face stays clearly visible, lit by the warm fire"
        ),
    },
    {
        "id": "cyberpunk",
        "rotulo": "Cyberpunk neon",
        "prompt": (
            "neon pink and cyan lights flicker across the scene, light rain falls, the person turns their "
            "head slowly toward the camera, reflections shimmer on wet surfaces"
        ),
        "continuacao": (
            "holographic glitches pass briefly over the background, the person smiles slightly at the "
            "camera, neon signs pulse, rain keeps falling"
        ),
    },
    {
        "id": "vento",
        "rotulo": "Vento e pétalas",
        "prompt": (
            "a gentle wind blows through the hair and clothes, a few flower petals drift through the air, "
            "the person looks at the camera, soft sunlight"
        ),
        "continuacao": (
            "more petals swirl around the person in the wind, they smile softly and tilt their head, "
            "warm golden sunlight"
        ),
    },
    {
        "id": "gelo",
        "rotulo": "Rainha do gelo",
        "prompt": (
            "frost slowly spreads across the ground, a few snowflakes fall around the person, breath "
            "visible in the cold air, hair moves in the cold wind"
        ),
        "continuacao": (
            "the person lifts one hand and an icy blue glow forms above the palm, snowflakes swirl around "
            "them, the face stays clearly visible"
        ),
    },
    {
        "id": "sutil",
        "rotulo": "Retrato vivo (sutil)",
        "prompt": (
            "the person blinks naturally, breathes, makes small natural head movements and a slight "
            "smile, hair moves slightly, realistic subtle motion"
        ),
        "continuacao": (
            "the person keeps looking at the camera, smiles a little more, small natural head movement, "
            "realistic subtle motion"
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
