# Gerador de multimapa

Perfis disponíveis:
- **Polo 1.0 TSI**, SW `10SW025758` (2,5 MB): `--modelo polo`
- **Toro**, SW `10SW0742021618G07C` (4 MB): `--modelo toro` (4 posições; Mapa 1 = original, Mapas 2-4 = cópias)

```
python3 gerador.py gerar --modelo polo --ori "POLO ORIG.bin" --perfil polo --out saida/
python3 gerador.py gerar --modelo toro --ori "TC1793_...bin" --perfil toro --out saida/
```
Gera `<MODELO>_MULTIMAPA.bin` (multimapa habilitado, posições extras = cópia da fábrica) e o CSV do WinOLS.
Recusa qualquer ORI que não seja exatamente o mesmo software, e não grava nada se algum trecho não bater.

Importante:
- **Corrija o checksum no WinOLS** antes de gravar na ECU. O gerador não calcula checksum.
- Não foi testado em ECU nem em emulador, só validado por comparação de arquivos.
- A referência usada para extrair o perfil tinha edições de tune em mapas fora do multimapa;
  essas **não** são copiadas.
- Detalhes do funcionamento: `ANALISE.md`.
- Toro: o `.bin` gerado coincide byte a byte com o multimapa de referência, que já era "limpo" (sem tune).
- Toro: o arquivo `TC1797_MEVD1729...bin` é outra leitura/ECU (milhões de bytes diferentes) e **não** é suportado por este perfil.
