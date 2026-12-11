# BMW 320 F30 (MEVD17.2.9 N20, SW 9VT9G40B) — ganchos v1 INERTE

**O que é:** o `F30_GANCHOS_v1_INERTE.bin` troca 380 leituras de endereço de mapa (251 mapas do CSV do StageX)
por um salto para um stub. Cada stub lê um ponteiro numa tabela em RAM (`0xD001D200..0xD001D5EC`);
se for zero, usa o endereço original. **Nenhum código escreve a tabela**, então com RAM zerada o carro deve
se comportar **exatamente como o original**. Não há gatilho, troca de posição nem cópias de mapas (isso é a v2).

**Para que serve:** testar na bancada as duas premissas que a análise não consegue provar:
1. a RAM em `0xD001D200` começa zerada;
2. a área `0x803A0000` (preenchida com `0xC3` na leitura) aceita código sem problema.

## Antes de gravar (obrigatório)
- **Corrigir o checksum** (StageX ou WinOLS). O arquivo altera código do ASW, então o checksum original fica inválido.
- Só em **bancada**, com forma de regravar o original (modo boot/BDM). **Não testar primeiro no carro.**
- A leitura base é a `BMW_320_F30_2015_POPS_SPORT.bin` (original x remap **não confirmado**).

## O que foi verificado (offline)
- 380/380 stubs e 380/380 saltos decodificados corretamente pelo Ghidra.
- Autoteste por emulação (Unicorn/TriCore): 380 stubs × 2 casos (tabela 0 e tabela com ponteiro), 0 falhas.
- Teste diferencial em contexto real: 377 janelas de código (movh.a…lea) executadas no original e no modificado
  com registradores/RAM aleatórios, estado final idêntico; 3 janelas não executáveis isoladas.
- Um erro de projeto foi achado por esses testes e corrigido antes da entrega (quando origem = destino do `lea`).

## O que NÃO foi verificado
- Execução na ECU real (nada foi testado em hardware), nem premissas 1 e 2 acima.
- Se outro trecho do código lê os mesmos mapas por um endereço montado de outro jeito (fica no original).
- Os 247 mapas do CSV sem ponto de gancho (torque monitoring, velocidade, knock...).
- Checksum/assinatura da ECU.

## Reproduzir
```
python3 gerador_f30.py --ori BMW_320_F30_2015_POPS_SPORT.bin --out saida/ --testar
python3 validar_f30.py BMW_320_F30_2015_POPS_SPORT.bin saida/F30_GANCHOS_v1_INERTE.bin <listagem_ghidra.txt>
```
(`listagem_ghidra.txt` vem de `../ghidra/dumpall.py`.) Requer `pip install unicorn`.

## Posições 2–4 (desenho) e busca do gatilho
- `posicoes_f30.py` gera `saida/F30_PREVIEW_4POS.bin` + `saida/F30_PREVIEW_4POS_WinOLS.csv` (251 mapas × 4 posições + 247 mapas "Comum"). Os slots das posições 2–4 são cópias de fábrica em área livre; **nada aponta para eles**, então o comportamento continua igual ao original. É só para ver o layout no WinOLS. Não é multimapa funcional.
- `GATILHO_F30.md`: resultado da busca por freio/piloto (não identificados), tabela de 667 sinais recebidos (`saida/rx_destinos_f30.csv`), entradas digitais por fio e variáveis prováveis.
- `re/`: scripts de análise (índice de RAM, tabela de sinais). Rodam sobre `f30_code.txt` (desmontagem linear do Ghidra).
