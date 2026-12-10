# BMW 128i 2.0 turbo — Bosch MEVD17.2.9 (TC1797, 4 MB)

Arquivo: `TC1797_MEVD1729__ d-20261113-170703.bin` (informado pelo dono como **original**; não verificado).
IDs: SW Bosch `1037540114`, calibração `9VT9EF0B`, boot `ME(D)/EDC17 SB_V16.00.00/1797`.
Ghidra: importa e decodifica com `tricore:LE:32:tc176x`, base `0x80000000`.

## Blocos (cabeçalho Bosch com início/fim/próximo)
| Offset | Conteúdo (pelo cabeçalho) |
|---|---|
| `0x000000` | boot (fim `0x8000FC00`) |
| `0x020000` | bloco até `0x8017FC00` |
| `0x220000` | bloco até `0x803FFC00` |
| IDs `MEVD1729__` | `0x1A`, `0x2001A`, `0x22001A` |

## Código x dados (taxa de instruções TriCore válidas, 16 KB de amostra)
- **Código:** `0x000208` (99,9%), `0x100000` (100%), `0x220100–0x395xxx` (97–100%, centenas de `call`).
- **Dados/calibração:** `0x20000–0xFFFFF`, `0x180000–0x1DFFFF`, `0x200000–0x21FFFF` (64–85% válidos, poucos `call`, entropia alta).

## Espaço livre (preenchido com `0xC3`, padrão Bosch de flash não usada)
| Faixa | Tamanho |
|---|---|
| `0x109844–0x17FB0C` | 472 KB |
| `0x1D9994–0x1FFB0C` | 152 KB |
| `0x214000–0x21FFFF` | 48 KB |
| `0x395AE4–0x3FFB70` | 424 KB (logo depois do código principal) |
| zeros: `0x20D777–0x214000` | 26 KB |

Confirmar antes de usar: se os blocos livres não são reservados pela ECU (ex.: setores usados em atualização/recalibração).

## O que falta para o multimapa
1. Lista de mapas (pack WinOLS/StageX/A2L) para o SW `1037540114`.
2. Achar no código onde cada mapa é lido (ganchos).
3. Variáveis de RAM do freio e do piloto automático. Na BMW esses sinais chegam por CAN, então o endereço depende do software (precisa de A2L/DAMOS ou datalog).
4. Checksum e eventual assinatura (não verificado).
