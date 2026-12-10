# Análise dos multimapas (Polo 1.0 TSI e Toro diesel)

Fonte: binários e CSVs do WinOLS enviados pelo dono dos carros. Desmontado com Ghidra 11.3.2
(TriCore, base `0x80000000`). Itens marcados **[inferência]** não foram confirmados.

## 1. Polo 1.0 TSI (SW `10SW025758`, flash 2,5 MB)

### Arquitetura
- ~200 pontos do código original (4 bytes cada) viraram `J` (opcode `1d`) para trampolins em `0x1E4000–0x1EACFB`.
- Cada trampolim lê o slot ativo em RAM e devolve o endereço do mapa daquele slot,
  ou o endereço de fábrica quando o slot é 255/desconhecido.
- Dados: 3 slots de 59 mapas em `0x275400–0x27FD2B`. A posição "fábrica" é sempre a última (usa o mapa original).
- A rotina principal em `0x1E4000` roda a partir de um hook em `0x10D218` e retorna em `0x10D21C`.

### Estado em RAM (`0xD001D750`)
| Off | Significado |
|---|---|
| 0 | posição atual (0..N-1) |
| 1 | slot ativo (0,1,2; 255 = fábrica) |
| 2 | número de posições N (2..4) |
| 4 | último valor lido da tabela de gatilho (detecção de borda) |
| 8 | 0x5A = inicializado |
| 0xC | status: 1 ok, 0xFE falhou checagem dos slots, 0xFF falhou assinatura do arquivo |
| 0x10 | contador de trocas |
| 0x14 | flag "acabou de trocar" |

### Configuração em flash (`0x275000`)
| Off | Valor atual | Significado |
|---|---|---|
| 0x00 | `0xD00090A4` | ponteiro RAM da variável de gatilho |
| 0x04 | `0xD000A59A` | ponteiro RAM da variável da trava (freio) |
| 0x08 | `0xD0009502` | ponteiro RAM usado na rotina da agulha |
| 0x0C | `0xFF` | FORCE: se < N, força essa posição; 255 = normal |
| 0x0D | `3` | posição ao ligar (3 = última = fábrica com N=4) |
| 0x10 | `2000` | fator da agulha (posição × 2000 mostrado ao trocar) |
| 0x14 | `4` | número de posições (vale no próximo key-on) |
| 0x20 + 8·N + pos | tabela | posição → slot (255 = fábrica) |

Tabela posição→slot: N=2: `[0,255]`; N=3: `[0,1,255]`; N=4: `[0,1,2,255]`.

### Lógica de troca
1. Lê o byte em `*(0xD00090A4)` e o usa como índice em `0x275100`.
   Valores 64–127 → posição anterior; 128–191 → próxima; resto → nada.
   Só age na **borda** (valor diferente do anterior e ≠ 0).
2. Trava: lê `*(0xD000A59A)` e usa como índice em `0x275200`; resultado 0 bloqueia.
   Hoje libera quando o **bit 3** do byte está setado (128 entradas = 1).
3. Troca com wrap (última→0, 0→última), incrementa contador e seta flag "trocou".
4. Rotina em `0x1E7000`: com flag ativa, escreve `(posição+1) × 2000` numa variável de saída
   (feedback pela "agulha" do painel **[inferência]**). Sem troca, repassa o valor original.

### Proteções embutidas
- Assinatura: confere 8 bytes em `0x17F02–0x17F09` (`05 87 04 c0 1d 07 35 08`); se diferir → status 0xFF e posição = última (fábrica).
- Sentinelas: confere valores de controle no início de 14 mapas dos slots (ex.: `0x10`, `0xF0C3`, `0x0C`); se diferir → status 0xFE.

### O que NÃO sei
- O que são as variáveis RAM `0xD00090A4` e `0xD000A59A` (precisa de símbolos/A2L ou datalog).
  O gatilho parece vir de um byte de estado com bits 6/7 e a trava do bit 3 **[inferência]**.

## 2. Toro diesel (SW `10SW074202`, TC1797, 4 MB)

### Arquitetura (diferente do Polo)
- Em vez de saltos na leitura de cada mapa, há uma **tabela de ponteiros em RAM** (`0xD001F100`, 59 entradas).
- ~59 stubs de 32 bytes em `0x1D2400+`: carregam o ponteiro da RAM; se for **nulo** usam o endereço original.
- Slots/dados em `0x1D8000–0x1EAAA3` (≈76 KB, 4 mapas × 59).
- Tabelas de ponteiros por posição: `0x1D3C00 + pos·0xEC` (59 ponteiros de 4 bytes). A posição 0 é toda zero = **Mapa 1 (ATUAL)/original**.
- Hook em `0x67FF2` (`j 0x801D2200`); rotina de estado em `0x1D2000`.

### Estado (RAM `0xD001F000`)
`+6` posição (0..3), `+7` leitura anterior da entrada, `+8` temporizador do feedback (decrementa por `*(0xD0008B28)`),
`+0xC` valor de feedback (posição × 2000), `+0x10` 1 = assinatura OK.

### Lógica de troca
- Lê um byte de entrada em `0xB0002CC1` e calcula bordas de subida.
- Com `bit0` ativo **e** meia-palavra em `0xB000205C` < 300: borda no `bit1` → posição +1; borda nos bits 2–4 → posição −1; `&3`.
- Ao trocar, carrega o temporizador (~1,5 milhão) e o feedback (posição × 2000) é gravado em `0xB00004FC` pela rotina `0x1D2200` **[inferência: saída de painel/agulha]**.
- Copia a tabela de ponteiros da posição para a RAM (59 palavras).
- Assinatura: confere 8 bytes de `0x17F00..0x17F0B` (XOR com constantes); se falhar, posição = 0 (original).

### O que NÃO sei
- Significado exato dos registradores `0xB0002CC1` e `0xB000205C` no TC1797 (conferir no manual) e qual botão/sensor é cada bit.

## 2b. Acionamento (informado pelo dono)
Troca = **pé no freio + botão do piloto automático**. Isso bate com o código:
- **Toro:** `bit0` do byte `0xB0002CC1` é o enabler (freio pressionado) e os demais bits são botões do piloto: `bit1` = próxima posição, bits 2–4 = posição anterior. Falta confirmar qual botão é cada bit (ex.: RES/+ e SET/−/CANCEL).
- **Polo:** `0xD000A59A` bit 3 = trava (freio) e `0xD00090A4` = estado do piloto (64–127 anterior, 128–191 próxima). É a mesma ideia, ainda **sem confirmação** de que seja o piloto automático.
- Não consegui confirmar o significado de `0xB000205C` < 300 no Toro (pode ser uma condição de segurança extra, como velocidade ou pedal) **[inferência: não confirmado]**.

## 3. Pontos em comum
Ambos: troca por borda de um sinal, trava de segurança no Polo, feedback pela mesma ideia de "agulha × 2000", checagem de assinatura com falha segura para o mapa de fábrica.

## 4. Como reproduzir
`multimapa/ghidra/dump.py` é um script Jython do Ghidra (desmontagem linear). Exemplo:
```
analyzeHeadless <proj> <nome> -import arq.bin -loader BinaryLoader -loader-baseAddr 0x80000000 \
  -processor tricore:LE:32:tc172x -noanalysis
analyzeHeadless <proj> <nome> -process arq.bin -noanalysis -scriptPath multimapa/ghidra -postScript dump.py 801e4000:200
```
