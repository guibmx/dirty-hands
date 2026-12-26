# Revisão do Dirty Hands e decisões da versão 2

Quatro revisões independentes (mercado, visão computacional, interação e código), uma rodada para tentar refutar as conclusões e uma revisão do código novo. As medidas vêm de simulação, de fotos de mãos e do Windows simulado (Wine). Nenhuma usou a câmera real.

## Defeitos da versão 1

| Defeito | Evidência | Onde |
| --- | --- | --- |
| Cursor anda em saltos de cerca de 40 px em movimento lento | reproduzido por 4 revisões | `os_controller.py`, `DEAD_ZONE` |
| Apontar inicia o scroll após cerca de 0,2 s, dependendo da distância | reproduzido | `gesture_engine.py`, `_get_scroll_pose` |
| Um movimento horizontal envia de 7 a 20 setas | reproduzido | `_detect_swipe`, sem intervalo mínimo |
| Pinça segurada repete cliques e não há arrasto | reproduzido | `update`, `CLICK_COOLDOWN` |
| O clique depende da distância da câmera | reproduzido | `PINCH_THRESHOLD` absoluto |
| Fechar a pinça desloca o cursor | cerca de 100 px em mão desenhada | cursor preso à ponta do indicador |
| Scroll continua até 2 s sem mão | reproduzido | `NO_HAND_TIMEOUT` |
| Atraso do filtro muda com o fps | 78 ms a 30 fps, 156 ms a 15 fps | `filters.py` |
| Resolução e fps configurados nunca são aplicados | 12 configurações sem uso | `config.py` |
| `mediapipe==0.10.8` não existe mais no PyPI | verificado | `requirements.txt` |

A zona morta explica os trancos em movimento lento, não um tremor com a mão parada. O double check corrigiu essa conclusão.

## Decisões

- **Continuar em Python.** O modelo já roda em código nativo. Trocar de linguagem custaria uma reescrita completa sem atacar os defeitos acima.
- **Movimento relativo com punho para reposicionar.** Reduz o efeito do ruído e evita esticar o braço até a borda da imagem.
- **Cursor guiado pela palma.** A pinça quase não move a palma.
- **Filtro One Euro com tempo real entre quadros.** Suave com a mão lenta, rápido com a mão rápida.
- **Uma ação por vez.** A máquina de estados impede mover, clicar e rolar ao mesmo tempo.
- **Medidas relativas ao tamanho da mão.** A distância da câmera deixa de mudar a sensação.
- **Punho reconhecido em 3D.** A regra 2D confundia mão semifechada com clique.
- **Sem swipe livre.** O movimento de volta da mão é ambíguo; virar página exige a pinça de três dedos.

## Achados na revisão da versão 2, todos corrigidos

1. O mouse físico movido devagar perdia para a mão.
2. A câmera virtual, uma vez aberta, não era trocada pela USB.
3. Fechar o punho no meio da pinça prendia o botão.
4. Assumir o mouse durante um arrasto devolvia o cursor ao lugar antigo.
5. Pinçar com os outros dedos fechados nunca clicava.
6. Perder a mão por um instante podia virar uma página.
7. Uma falha ao ler o cursor deixava o controle aparentando estar ligado.
8. A velocidade escolhida se perdia ao fechar rápido.
9. Uma exceção no painel congelava a interface.

## Ajuste com a primeira gravação real

A gravação de 6 minutos mostrou que a pinça natural é feita com os outros dedos recolhidos. As regras da primeira entrega ignoravam esse formato.

- Toques rápidos de 0,1 s eram descartados: 0 de 4 reconhecidos em um trecho claro, agora 4 de 4.
- Cliques reconhecidos na mesma gravação: de 24 para 44.
- Scroll e botão direito passaram a usar indicador e médio juntos.
- Um único quadro ruim não solta mais a pinça.
- O clique acontece onde o cursor estava antes de os dedos fecharem.
- A câmera entrega 25 fps constantes, em todos os modos testados. É o limite dela, então o cursor passou a ser suavizado entre os quadros.

Trechos dessa gravação, só com os pontos da mão, viraram testes em `tests/recorded_hand.json`.

## O que só a câmera real responde

- fps, luz e atraso reais
- proporções da sua pinça
- tremor natural da sua mão
- cansaço após uso longo

## Próximos passos

1. Usar por alguns dias e anotar o que incomoda.
2. Gerar um executável.

A versão 1 foi removida e continua no histórico do git, no commit `68acf99`.
