"""Roda no ambiente do MuseTalk (venv-musetalk), nunca importado pelo app.

Versao propria da inferencia do MuseTalk 1.5 (MIT), com duas diferencas:
- quadro sem rosto (efeito cobrindo a cara, por exemplo) fica como esta, em vez
  de ser pulado; o original pulava e o video saia cortado no primeiro buraco;
- cada quadro usa o proprio recorte do rosto, sem desalinhar a lista.

Le um pedido JSON da entrada padrao. Grava um MP4 sem audio, com o mesmo
numero de quadros do video de entrada. Responde um JSON na saida padrao.
"""

import json
import os
import subprocess
import sys


def main() -> None:
    # com -I o PYTHONIOENCODING e ignorado, e o MuseTalk imprime caracteres chineses
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    pedido = json.load(sys.stdin)
    pasta = pedido["musetalk"]
    os.chdir(pasta)  # o MuseTalk carrega os pesos por caminhos relativos (./models/...)
    sys.path.insert(0, pasta)

    import cv2
    import numpy as np
    import torch
    from transformers import WhisperModel

    from musetalk.utils.audio_processor import AudioProcessor
    from musetalk.utils.blending import get_image
    from musetalk.utils.face_parsing import FaceParsing
    from musetalk.utils.preprocessing import coord_placeholder, get_landmark_and_bbox, read_imgs
    from musetalk.utils.utils import load_all_model

    ffmpeg = pedido["ffmpeg"]
    temp = pedido["temp"]
    fps = float(pedido["fps"])
    margem = 10  # extra_margin da v1.5
    entrada = os.path.join(temp, "quadros")
    saida_img = os.path.join(temp, "boca")
    os.makedirs(entrada, exist_ok=True)
    os.makedirs(saida_img, exist_ok=True)

    subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-i", pedido["video"], "-start_number", "0",
                    os.path.join(entrada, "%08d.png")], check=True)
    imagens = sorted(os.path.join(entrada, n) for n in os.listdir(entrada) if n.endswith(".png"))
    if not imagens:
        raise SystemExit("sem quadros no video")

    dispositivo = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    with torch.no_grad():
        vae, unet, pe = load_all_model(unet_model_path=pedido["unet"], vae_type="sd-vae",
                                       unet_config=pedido["unet_config"], device=dispositivo)
        pe, vae.vae, unet.model = pe.half().to(dispositivo), vae.vae.half().to(dispositivo), unet.model.half().to(dispositivo)
        tipo = unet.model.dtype
        tempos = torch.tensor([0], device=dispositivo)
        audio_proc = AudioProcessor(feature_extractor_path="./models/whisper")
        whisper = WhisperModel.from_pretrained("./models/whisper").to(device=dispositivo, dtype=tipo).eval()
        whisper.requires_grad_(False)
        fp = FaceParsing(left_cheek_width=90, right_cheek_width=90)

        coords, quadros = get_landmark_and_bbox(imagens, 0)
        validos = [i for i, c in enumerate(coords) if c != coord_placeholder]
        if not validos:
            print(json.dumps({"erro": "sem_rosto"}), flush=True)
            raise SystemExit(3)

        def recorte(i):
            x1, y1, x2, y2 = coords[i]
            y2 = min(y2 + margem, quadros[i].shape[0])
            return int(x1), int(y1), int(x2), int(y2)

        latentes = {}
        for i in validos:
            x1, y1, x2, y2 = recorte(i)
            rosto = cv2.resize(quadros[i][y1:y2, x1:x2], (256, 256), interpolation=cv2.INTER_LANCZOS4)
            latentes[i] = vae.get_latents_for_unet(rosto)

        feats, comprimento = audio_proc.get_audio_feature(pedido["audio"])
        pedacos = audio_proc.get_whisper_chunk(feats, dispositivo, tipo, whisper, comprimento, fps=fps,
                                               audio_padding_length_left=2, audio_padding_length_right=2)
        total = len(quadros)
        n_audio = len(pedacos)
        lote = 4
        alvo = [i for i in validos]
        for inicio in range(0, len(alvo), lote):
            idx = alvo[inicio:inicio + lote]
            # o audio foi completado ate o fim do video: o pedaco i casa com o quadro i
            w = torch.stack([pedacos[min(i, n_audio - 1)] for i in idx]).to(dispositivo)
            lat = torch.cat([latentes[i] for i in idx], dim=0).to(dispositivo, dtype=tipo)
            pred = unet.model(lat, tempos, encoder_hidden_states=pe(w)).sample
            for i, boca in zip(idx, vae.decode_latents(pred)):
                x1, y1, x2, y2 = recorte(i)
                boca = cv2.resize(boca.astype(np.uint8), (x2 - x1, y2 - y1))
                quadros[i] = get_image(quadros[i], boca, [x1, y1, x2, y2], mode="jaw", fp=fp)

    for i, q in enumerate(quadros):  # todos os quadros, com ou sem rosto
        cv2.imwrite(os.path.join(saida_img, f"{i:08d}.png"), q)
    subprocess.run([ffmpeg, "-y", "-v", "error", "-nostdin", "-framerate", f"{fps:g}", "-i",
                    os.path.join(saida_img, "%08d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
                    pedido["saida"]], check=True)
    print(json.dumps({"quadros": total, "com_rosto": len(validos)}), flush=True)


if __name__ == "__main__":
    main()
