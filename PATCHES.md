# Correções aplicadas no PlenoptiCam 0.9.1

> **Legado.** O pipeline atual (`campo_luz.py`) não usa o PlenoptiCam. Estas
> correções só importam se alguém for rodar os scripts antigos ou reinstalar o
> pacote no `venv-pc`. As fixações de NumPy e SciPy, essas sim, continuam
> valendo — o venv inteiro depende delas.

O projeto está parado desde ~2021 e nunca foi testado com a Lytro de 1a geração.
Estas mudanças estão aplicadas em `venv-pc/` e somem se o pacote for reinstalado.

## Dependências
NumPy fixado em <2 e SciPy em <1.12 (o pacote usa `np.bool8` e `scipy.misc.face`,
ambos removidos das versões atuais). Precisa de `brew install python-tk@3.11`.

## lfp_reader/lfp_decoder.py

1. **Roteamento de `.raw`**: `SUPP_FILE_EXT[2:]` inclui `.raw`, então todo arquivo
   `.raw` caía no decodificador de pacotes de calibração e a função `decode_raw()`
   logo abaixo era código morto. Trocado para `SUPP_FILE_EXT[3:]`.

2. **Metadados de cor**: `decode_raw()` não lia balanço de branco, matriz de cor
   nem gama — um dump cru não tem como carregá-los. Passa a ler o JSON companheiro
   que `prep_lightfield.py` grava em `lf/lf.json`.

## Contornos, não corrigidos no código

- **Pasta de saída**: o leitor grava um TIFF intermediário na pasta de saída antes
  da CLI criá-la. Isso aborta tudo silenciosamente (as etapas seguintes viram
  no-op e o erro só aparece muito depois). `lightfield.sh` cria a pasta antes.

- **Grade que encosta na borda**: o método de calibração padrão percorre a grade
  de microlentes passo a passo e quebra quando ela chega na borda da imagem, como
  acontece na F01 (os centroides começam a 8 px da borda). Por isso usamos
  `-m corn-fit`, que ajusta pelos cantos e não depende dessa varredura.

- **Byte extra**: os `.RAW` da câmera têm 1 byte a mais (16.137.601). O decodificador
  divide os bytes em trincas e quebra. `prep_lightfield.py` corta esse byte.

- **1 canal vs 3**: a imagem branca precisa ter 1 canal, senão a remoção de vinheta
  falha ao tentar converter para cinza. Não dá para desligar a vinheta pela CLI
  (`--vign` só liga, e o padrão já é ligado).
