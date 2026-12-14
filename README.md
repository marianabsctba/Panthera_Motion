# Panthera Motion

Sua foto vira vídeo com inteligência artificial, sem sair do seu computador.

**Powered by Mariana BS**

Você escolhe uma foto, um tema (feitiço, fogo, cyberpunk, gelo...) e o movimento de câmera. O Panthera Motion gera um clipe curto em que a pessoa da foto ganha vida: pisca, vira a cabeça, o cabelo mexe, a fumaça sobe e o feitiço sai da varinha.

## O que roda onde

Tudo acontece no seu computador. A foto e o texto não vão para a internet.

| Parte | O que é | Onde roda |
|---|---|---|
| App | Tela no navegador e servidor em Python (FastAPI) | `127.0.0.1:8420` |
| Motor | [ComfyUI](https://github.com/comfyanonymous/ComfyUI) com o nó [ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) | `127.0.0.1:8188`, sem acesso à internet (`--offline`) |
| Modelo | [Wan 2.2 TI2V 5B](https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B) comprimido em GGUF (Q5_K_M) | Placa de vídeo NVIDIA |

A internet só é usada na instalação, para baixar o motor e os modelos.

## O que precisa

- Windows 10 ou 11
- Placa NVIDIA com 6 GB de memória de vídeo ou mais, com driver 580 ou mais novo (CUDA 13)
- 16 GB de RAM (32 GB é melhor)
- Uns 20 GB livres em disco
- [Python 3.12](https://www.python.org) e [Git](https://git-scm.com)

## Instalar e usar

```powershell
.\install.ps1
```

O motor e os modelos vão para `D:\PantheraMotion`. Para outro lugar:

```powershell
.\install.ps1 -Base E:\PantheraMotion
```

Para ligar (abre o navegador sozinho):

```powershell
.\start.ps1
```

Para desligar:

```powershell
.\stop.ps1
```

`uninstall.ps1` remove o motor e os modelos, e pergunta antes de apagar os seus vídeos.

## Quanto demora

Gerar vídeo é pesado. Numa RTX 4050 de notebook (6 GB):

| Qualidade | Tamanho (16:9) | Uso |
|---|---|---|
| Rascunho | 640 × 352 | Testar a ideia e a semente |
| Padrão | 960 × 544 | Bom para celular |
| Máxima | 1280 × 704 | Resolução nativa do modelo, bem mais lenta |

Os tempos medidos estão em [Tempos medidos](#tempos-medidos). A dica é gerar em Rascunho até achar a semente boa e depois repetir em qualidade maior com a mesma semente.

## Como escrever o que acontece

O modelo entende melhor em inglês. Os temas já escrevem o texto, e você pode editar. Funciona bem descrever:

1. O que a pessoa faz (olha pra câmera, ergue a mão, sorri)
2. O que acontece em volta (fumaça, faíscas, vento, chuva)
3. A luz e o clima (neon, pôr do sol, luz dramática)

A câmera e o estilo são somados ao texto automaticamente.

## Segurança e privacidade

- O app e o motor só aceitam conexões do próprio computador (`127.0.0.1`).
- O app recusa pedidos com outro `Host` (protege contra DNS rebinding) e de outras origens (CSRF).
- A foto é conferida pelo conteúdo, não só pela extensão, tem limite de tamanho e é regravada em PNG sem metadados (o EXIF, com GPS e modelo do celular, some).
- Nomes de arquivo nunca vêm do usuário: cada geração tem um identificador aleatório.
- A página tem Content Security Policy restrita e não carrega nada de fora.
- Não há telemetria.
- Apagar uma geração remove a foto e o vídeo do disco, mas isso não é apagamento forense.

## Desenvolvimento

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest
```

Os testes usam um motor falso só para testar a API. A geração de verdade foi testada com o motor real (veja abaixo).

```
app/
  main.py       servidor, rotas e acompanhamento das gerações
  comfy.py      conversa com o ComfyUI (HTTP e WebSocket)
  workflow.py   o fluxo do Wan 2.2 montado para o ComfyUI
  presets.py    formatos, qualidades, durações e temas
  imagem.py     validação e preparo da foto
  db.py         histórico em SQLite
web/            a tela (HTML, CSS e JavaScript puros)
```

## Tempos medidos

Ainda sendo medidos.

## Créditos

- Modelo Wan 2.2 (Apache 2.0), da equipe Wan
- ComfyUI (GPL-3.0) e ComfyUI-GGUF (Apache 2.0), usados como programas separados, por HTTP
- Fonte da assinatura: Mr De Haviland (SIL Open Font License)

## Licença

MIT. Veja [LICENSE](LICENSE).

<p align="center">
  <strong>Panthera Motion</strong><br>
  Sua foto vira vídeo, sem sair do seu computador.<br><br>
  <strong>Powered by Mariana BS</strong>
</p>
