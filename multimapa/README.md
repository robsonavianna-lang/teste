# Gerador de multimapa

Perfil disponível: **Polo 1.0 TSI, SW 10SW025758** (2,5 MB).

```
python3 gerador.py gerar --ori "POLO ORIG.bin" --perfil polo --out saida/
```
Gera `POLO_MULTIMAPA.bin` (multimapa habilitado, posições 1-3 = cópia da fábrica) e o CSV do WinOLS.
Recusa qualquer ORI que não seja exatamente o mesmo software, e não grava nada se algum trecho não bater.

Importante:
- **Corrija o checksum no WinOLS** antes de gravar na ECU. O gerador não calcula checksum.
- Não foi testado em ECU nem em emulador, só validado por comparação de arquivos.
- A referência usada para extrair o perfil tinha edições de tune em mapas fora do multimapa;
  essas **não** são copiadas.
- Detalhes do funcionamento: `ANALISE.md`.
