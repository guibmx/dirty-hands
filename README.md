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

<table>
  <tr>
    <td align="center" valign="top" width="25%">
      <img src="docs/gestos/ligar.svg" width="200" alt="Palma aberta para a câmera, parada por 0,5 s"><br>
      <strong>Ligar</strong><br>
      Palma aberta para a câmera, parada por 0,5 s
    </td>
    <td align="center" valign="top" width="25%">
      <img src="docs/gestos/mover.svg" width="200" alt="Mova a mão, como em um touchpad"><br>
      <strong>Mover o cursor</strong><br>
      Mova a mão, como em um touchpad
    </td>
    <td align="center" valign="top" width="25%">
      <img src="docs/gestos/soltar.svg" width="200" alt="Feche o punho para reposicionar a mão; por 4 s, desliga"><br>
      <strong>Soltar o cursor</strong><br>
      Feche o punho para reposicionar a mão; por 4 s, desliga
    </td>
    <td align="center" valign="top" width="25%">
      <img src="docs/gestos/clicar.svg" width="200" alt="Encoste polegar e indicador; duas vezes, duplo clique"><br>
      <strong>Clicar</strong><br>
      Encoste polegar e indicador; duas vezes, duplo clique
    </td>
  </tr>
  <tr>
    <td align="center" valign="top" width="25%">
      <img src="docs/gestos/arrastar.svg" width="200" alt="Segure polegar e indicador e mova a mão"><br>
      <strong>Arrastar</strong><br>
      Segure polegar e indicador e mova a mão
    </td>
    <td align="center" valign="top" width="25%">
      <img src="docs/gestos/botao-direito.svg" width="200" alt="Encoste polegar, indicador e médio e solte"><br>
      <strong>Botão direito</strong><br>
      Encoste polegar, indicador e médio e solte
    </td>
    <td align="center" valign="top" width="25%">
      <img src="docs/gestos/rolar.svg" width="200" alt="Segure os três dedos e suba ou desça a mão"><br>
      <strong>Rolar a página</strong><br>
      Segure os três dedos e suba ou desça a mão
    </td>
    <td align="center" valign="top" width="25%">
      <img src="docs/gestos/virar-pagina.svg" width="200" alt="Segure os três dedos: esquerda avança, direita volta"><br>
      <strong>Virar a página</strong><br>
      Segure os três dedos: esquerda avança, direita volta
    </td>
  </tr>
</table>

As imagens mostram a mão como ela aparece no painel do programa. Na pinça, os outros dedos podem ficar abertos ou fechados.

**Para parar:** mexa no mouse ou digite. **Ctrl+Alt+G** pausa e volta.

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
| `camera_test.py` | teste dos modos da câmera |

```powershell
.\venv\Scripts\python.exe -m pip install pytest
.\venv\Scripts\python.exe -m pytest
```
