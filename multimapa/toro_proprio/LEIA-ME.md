# Motor próprio de multimapa — Toro (EDC17C69 / TC1797)

Código nosso, escrito do zero (montador TriCore + gerador + validação por emulação). A única coisa que vem de fora é o **ORI**
do carro e a **lista de mapas** (CSV do WinOLS). Nenhum byte de multimapa de terceiros é copiado.

## Como funciona (resumo)

1. O código original acha cada mapa assim: `ld.a aS,[a9]off1` (a tabela de endereços fica na flash em `0x1D08C4`, valores na
   janela espelho `0x8080_0000` = arquivo `0x200000+`) e depois `lea a4,[aS]off2`. Resultado = **ponteiro do mapa**
   (cabeçalho: curva 1-D tem 2 bytes `{n}`; mapa 2-D tem 4 bytes `{nX,nY}`; depois eixos e dados).
2. Existem **86 pontos** `lea a4,[aS]off2` que calculam o ponteiro dos **59 mapas** (achados só pelo ORI, `descobre_sitios_toro.py`).
   Cada um vira `j stub`.
3. O stub lê o ponteiro do mapa na RAM (`0xD001F100 + 4*idx`): **0 = faz o `lea` original**; ≠ 0 = usa o ponteiro (cópia do mapa).
   Em 13 pontos `aS == a4`: o stub empilha `a2` de verdade (`lea a10,[a10]-8`), então é seguro com interrupções.
4. A **rotina de estado** (gancho no `st.b 0xB0002CC1`, byte de flags de freio/botões do piloto) detecta bordas de subida:
   freio (bit0) pressionado **e** `*(0xB000205C) < 300` (carro parado) + borda do bit1 → posição+1; borda de bit2..4 → posição−1;
   módulo 4. Depois copia a tabela de ponteiros da posição (`0x1D3C00 + 236*pos`) para a RAM.
   Posição 0 = tabela de zeros = código original. Na partida, um gancho nosso zera a RAM do multimapa (o startup original não
   zera essa faixa — ver abaixo); o *cookie* ainda protege o estado contra RAM suja.
5. **Feedback**: por ~1,5 s o sinal `0xB00004FC` (cópia de saída, provavelmente rotação enviada ao painel) mostra `(pos+1)*2000` (opcional: `--sem-feedback`).

Layout da flash (todo na área livre `0xC3` do ORI): rotina de estado `0x1D2000`, feedback `0x1D2200`, stubs `0x1D2400`,
tabelas de ponteiros `0x1D3C00`, rotina de partida `0x1D4000`, cópias dos mapas (posições 2-4) `0x1D8000..0x1EAAB0`.
RAM: estado `0xD001F000` (+0 pos, +1 prev, +4 timer, +8 feedback, +12 cookie), tabela `0xD001F100`.

## Como foi validado (tudo em emulação Unicorn, nada em carro)

| Teste | Resultado |
|---|---|
| `verifica_tcasm.py` — remonta ~263 mil instruções reais da desmontagem do ORI e compara byte a byte | 0 erros |
| `valida_toro.py` [1] — cada um dos 86 pontos, ponteiro 0 e ponteiro ≠ 0; todos os outros registradores preservados | 172/172 |
| `valida_toro.py` [2] — rotina de estado vs modelo em Python (RAM limpa e suja, 8000 passos aleatórios) | 8000/8000 |
| `valida_toro.py` [3-5] — feedback, cópias idênticas ao mapa de fábrica, só a área livre + 89 ganchos mudam | ok |
| `valida_toro.py` [6] — rotina de partida com lixo na RAM: zera só `0xD001F000..0xD001F200`, registradores preservados | 20/20 |
| teste cruzado (fora do repo) — mesma entrada em nossa rotina e na da referência comercial: posição, timer, feedback, tabela | 15000/15000 iguais |
| `valida_lookup.py` — **funções reais de interpolação do ORI** (`0x800A7286` mapa 2-D, `0x800A726C` curva) com ponteiro original × ponteiro de cada cópia | 3456/3456 iguais |
| mesmo teste com 1 mapa editado numa cópia | detecta a diferença (o teste é sensível) |

## O que NÃO foi provado (honesto)

* Nada foi testado em carro nem em bancada. A emulação não reproduz timing, interrupções, CAN, watchdog.
* ~~Premissa de RAM zerada no boot~~ — **resolvido**: o startup da Bosch só zera as 5 primeiras entradas da tabela de seções
  (`mov.a a5,#4` + `loop`); a faixa `0xD0019370..0xD0020000`, onde fica a RAM do multimapa, **não** é zerada. Agora o bin tem um
  gancho de partida (`partida.py`, no `isync` logo depois desse laço, `0x8006CDFC`) que zera `0xD001F000..0xD001F200` em toda
  partida, antes de qualquer tarefa. Testado em emulação com lixo na RAM (`valida_toro.py` [6]).
* Os significados de `0xB0002CC1` (bit0 freio / bit1 botão +/ bits2-4 botão −), `0xB000205C` (<300 = parado) e `0xB00004FC`
  (feedback) vêm da análise do ORI + do comportamento da rotina comercial; a rotina própria reproduz o mesmo comportamento.
  O gesto no carro real ("pé no freio + botão do piloto") só se confirma com teste.
* O checksum **não** é corrigido aqui (WinOLS/ferramenta de gravação deve corrigir) — o arquivo mexe em ~80 KB.
* O torque monitoring (limitadores de torque) precisa acompanhar quando você editar os mapas das posições 2-4.

## Reprodutibilidade

```
python3 descobre_sitios_toro.py desmontagem_ghidra.txt ORI.bin LISTA.csv toro_sitios.json   # só se mudar de software
python3 toro.py --ori ORI.bin --csv LISTA.csv --out saida/                                  # gera bin + csv do WinOLS
python3 valida_toro.py ORI.bin saida/TORO_MULTIMAPA_PROPRIO.bin LISTA.csv                    # precisa de `pip install unicorn`
python3 valida_lookup.py saida/TORO_MULTIMAPA_PROPRIO.bin LISTA.csv
```
