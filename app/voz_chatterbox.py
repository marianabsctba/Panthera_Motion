"""Roda no ambiente proprio do Chatterbox (venv-voz), nunca importado pelo app.

Le um pedido JSON da entrada padrao, gera a fala parte por parte e grava um
WAV mono 16 bits. Responde um JSON com a duracao na saida padrao.
"""

import json
import sys


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    pedido = json.load(sys.stdin)
    import torch
    import torchaudio
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS

    dispositivo = pedido["dispositivo"] if torch.cuda.is_available() else "cpu"
    modelo = ChatterboxMultilingualTTS.from_local(pedido["pesos"], dispositivo)
    pausa = torch.zeros(1, int(modelo.sr * 0.25))
    pedacos = []
    for i, parte in enumerate(pedido["partes"]):
        wav = modelo.generate(
            parte, language_id="pt", audio_prompt_path=pedido["referencia"] if i == 0 else None,
            exaggeration=pedido["exagero"], cfg_weight=pedido["cfg"],
        )
        if pedacos:
            pedacos.append(pausa)
        pedacos.append(wav.detach().cpu())
    tudo = torch.cat(pedacos, dim=-1).clamp(-1.0, 1.0)
    torchaudio.save(pedido["destino"], tudo, modelo.sr, encoding="PCM_S", bits_per_sample=16)
    print(json.dumps({"segundos": round(tudo.shape[-1] / modelo.sr, 2), "dispositivo": dispositivo}), flush=True)


if __name__ == "__main__":
    main()
