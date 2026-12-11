# BMW 320 F30 2015 — MEVD17.2.9 N20 B20 (TC1797, 4 MB)

Arquivos: `BMW_320_F30_2015_POPS_SPORT.bin` + `BMW_320_F30_2015_POPS_SPORT_WINOLS.csv` (498 mapas, exportado do StageX).
IDs: calibração `9VT9G40B`, ASW `MEVD17.2.9-CB_L6C-D6.2.0_G.5.18.1`, `10SW017243`.
Original x remap: **não confirmado**. Eu havia inferido remap só pelo nome ("POPS SPORT"), mas os mapas de som em modo Sport existem de fábrica. O dono acredita que é original (o StageX mostra uma etiqueta "ORIGINAL" no projeto, como no Toro). O zip reenviado tem o mesmo hash (`f7a2645132d7`).

## CSV x BIN
Eixos do CSV monotônicos: F30 = 79% (220/279); 128i = 18% (51/279). O CSV é da F30, não da 128i.
A 128i (`9VT9EF0B`, ASW `G.5.15.1`) tem código em outros endereços (2-5% de bytes iguais nas áreas de código).
Plano B para portar o CSV: casar mapas pelos eixos (147 de 341 achados de forma única; `ghidra/match_axes.py`).

## Como o código lê os mapas (linearização com Ghidra, `ghidra/dumpall.py` + `ghidra/xref_f30.py`)
- Código: `0x220000–0x395AE4` e `0x100000–0x109844` (494 mil instruções).
- Padrão dominante: `movh.a aR,#hi` + `lea aR,[aR]lo` montando o **endereço absoluto do início da estrutura do mapa**
  (início = menor endereço de eixo − 2 ou − 4, ou o próprio dado nos escalares), em 1-2 pontos do código por mapa.
- **310 dos 498 mapas (62%)** têm referência absoluta exata no código → ganchos no estilo do Polo (trocar a carga do endereço por salto).
- `ld.a [a9]off` (3466 usos, 390 offsets): tabela de literais em flash perto de `0x055C4C`; **não aponta para mapas** (0 coincidências) — são variáveis.
- Os 188 restantes (escalares por base+offset, torque monitoring etc.) precisam de outro padrão de busca.

Cobertura por pasta (resumo): ignição 48/50, torque limiters 32/36, torque request 20/23, wastegate 17/20 + PID 9/9,
boost calc 16/18, air charge 15/15, lambda 12/13, pops&bangs 12/12, cames 28/28 + 24/24, válvula 13/13;
**0%**: torque monitoring 0/40, velocidade 0/26, knock 0/15, exhaust flaps 0/24, map sensors 0/8.
Atenção: os mapas de *torque monitoring* (segurança) precisam acompanhar os de torque limiters, senão a ECU pode entrar em limp.

## Pendências
1. Gatilho (freio + botão do piloto): **não identificado** só pelo arquivo (sinais entram pelo PCP; ver `bmw/GATILHO_F30.md`: tabela de 667 sinais, 9 entradas por fio, variáveis prováveis). Precisa de datalog ou A2L/DAMOS.
2. Escolher o conjunto de mapas por posição (ou todos os 498).
3. Espaço livre para trampolins/slots (nesta família: `0xC3` depois do código; confirmar no arquivo da F30).
4. Checksum/assinatura (não verificado).
5. Confirmar que o arquivo é original (etiqueta ORIGINAL no StageX ou comparação com outra leitura).

## Variáveis de RAM (sem A2L) — resultado da busca de gatilho
Método: para cada mapa com referência exata no código, listar as variáveis de RAM lidas nas ~45 instruções antes da leitura e
agrupar pela unidade dos eixos (`ghidra/var_by_unit.py`). Base `a0` = `0xD00079D8` (setada no boot).

| Variável | Evidência | Confiança |
|---|---|---|
| `0xD00000B2` = rotação (RPM) | aparece antes de 140 mapas; 68% dos mapas com eixo RPM; eixos típicos %×RPM | **alta** |
| `0xD0000118` = temperatura (deg C) | 56% dos mapas com eixo deg C; comparada com limiar no launch control | média |
| `0xD0005144` = pedal ou velocidade | em 12 dos 20 mapas "Engine torque request" (eixos % × km/h); não distingue qual dos dois | **baixa/ambígua** |
| `0xD0009CF0` = pedal (?) | comparada com "Minimum pedal position for launch control" (`0x18662C`) em `0x80245D8C` | média |
| Freio, botões do piloto | **não encontrados** (chegam por CAN) | — |

Sem leitura de RAM no carro (ETK/XCP/BDM) ou A2L, não há como confirmar pedal/velocidade/freio/piloto.
