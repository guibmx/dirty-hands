# Dirty Hands

Controle do PC por gestos, com uma webcam comum. Feito para ler HQs e navegar com as mãos ocupadas ou sujas.

Requer Windows 10 ou 11 e Python 3.12.

## Instalar

```powershell
git clone https://github.com/guibmx/dirty-hands.git
cd dirty-hands
py -3.12 -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Rodar

```powershell
.\venv\Scripts\python.exe -m dirty_hands
```

## Gestos

| Gesto | Efeito |
| --- | --- |
| Palma aberta para a câmera por 0,5 s | liga o controle |
| Mover a mão | move o cursor, como em um touchpad |
| Fechar o punho | solta o cursor para reposicionar a mão; por 4 s, desliga |
| Polegar + indicador | clica; duas vezes, duplo clique; segurar e mover, arrasta |
| Polegar + indicador + médio juntos | botão direito |
| Os três dedos juntos e subir ou descer | rola a página |
| Os três dedos juntos e mover para o lado | vira uma página |
| Mexer no mouse, digitar ou Ctrl+Alt+G | interrompe na hora (Ctrl+Alt+G também pausa) |

O anel em volta do cursor fecha conforme a pinça se aproxima e muda de cor conforme a ação.

## Ajustar

- **Calibrar** (no painel) mede a sua pinça em 20 segundos. Encoste bem os dedos em cada repetição.
- **Velocidade do cursor** fica no painel.
- O resto está em `%APPDATA%\dirty-hands\settings.json`. Os nomes e padrões estão em `settings.py`.
- Cursor tremendo com a mão parada: diminua `filter_min_cutoff` (padrão 1.5).
- Cursor atrasado em movimentos lentos: aumente `filter_min_cutoff`.

## Câmera

O programa procura uma câmera com "usb" no nome e nunca abre câmeras virtuais por conta própria.

```powershell
.\venv\Scripts\python.exe -m dirty_hands --listar-cameras
.\venv\Scripts\python.exe -m dirty_hands --camera "parte do nome"
.\venv\Scripts\python.exe -m dirty_hands --testar-camera
```

O último comando mede os modos da câmera e salva o que entrega mais quadros por segundo.

## Limites

- Janelas abertas como administrador ignoram os gestos.
- Pouca luz piora o rastreamento e, em algumas câmeras, reduz os quadros por segundo.
- `--gravar sessao.jsonl` salva só os pontos da mão, sem imagem, para ajuste fino.

## Código

Fica em `dirty_hands/`. As decisões de projeto estão em [docs/revisao-v2.md](docs/revisao-v2.md).

| Arquivo | Papel |
| --- | --- |
| `hand.py` | geometria da mão |
| `pointer.py` | filtro One Euro e ganho do cursor |
| `gestures.py` | máquina de estados |
| `motion.py` | cursor, roda e prioridade do mouse físico |
| `windows.py` | chamadas ao Windows |
| `camera.py`, `tracker.py`, `vision.py`, `output.py` | captura, modelo e threads |
| `interface.py`, `calibration.py`, `settings.py` | painel, calibração e configurações |

```powershell
.\venv\Scripts\python.exe -m pip install pytest
.\venv\Scripts\python.exe -m pytest
```
