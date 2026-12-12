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
   Posição 0 = tabela de zeros = código original. RAM suja no boot: um *cookie* zera o estado na primeira chamada.
5. **Feedback**: por ~1,5 s o sinal `0xB00004FC` (cópia de saída, provavelmente rotação enviada ao painel) mostra `(pos+1)*2000` (opcional: `--sem-feedback`).

Layout da flash (todo na área livre `0xC3` do ORI): rotina de estado `0x1D2000`, feedback `0x1D2200`, stubs `0x1D2400`,
tabelas de ponteiros `0x1D3C00`, cópias dos mapas (posições 2-4) `0x1D8000..0x1EAAB0`.
RAM: estado `0xD001F000` (+0 pos, +1 prev, +4 timer, +8 feedback, +12 cookie), tabela `0xD001F100`.

## Como foi validado (tudo em emulação Unicorn, nada em carro)

| Teste | Resultado |
|---|---|
| `verifica_tcasm.py` — remonta ~263 mil instruções reais da desmontagem do ORI e compara byte a byte | 0 erros |
| `valida_toro.py` [1] — cada um dos 86 pontos, ponteiro 0 e ponteiro ≠ 0; todos os outros registradores preservados | 172/172 |
| `valida_toro.py` [2] — rotina de estado vs modelo em Python (RAM limpa e suja, 8000 passos aleatórios) | 8000/8000 |
| `valida_toro.py` [3-5] — feedback, cópias idênticas ao mapa de fábrica, só a área livre + 88 ganchos mudam | ok |
| teste cruzado (fora do repo) — mesma entrada em nossa rotina e na da referência comercial: posição, timer, feedback, tabela | 15000/15000 iguais |
| `valida_lookup.py` — **funções reais de interpolação do ORI** (`0x800A7286` mapa 2-D, `0x800A726C` curva) com ponteiro original × ponteiro de cada cópia | 3456/3456 iguais |
| mesmo teste com 1 mapa editado numa cópia | detecta a diferença (o teste é sensível) |

## O que NÃO foi provado (honesto)

* Nada foi testado em carro nem em bancada. A emulação não reproduz timing, interrupções, CAN, watchdog.
* Premissa herdada do desenho de qualquer multimapa por ponteiros: antes da 1ª chamada da rotina de estado, a RAM em `0xD001F100`
  deve valer 0 (o startup do Bosch inicializa a DSPR por causa do ECC). Se não valer, os stubs leriam lixo. **Confirmar na bancada.**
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

## Polo 1.0 TSI (SW 10SW025758) — `polo.py`

Mesma ideia, mas o firmware do Polo acha os mapas **por grupo**, não por mapa:

* `ld.a aD,[a9]off1` (a9 = `0x801E2650`, tabela de literais na flash) carrega o ponteiro-base de um **grupo**: são **12 grupos**
  (`off1` = 0x280, 0x284, 0x4D8, 0x5E8, 0x820, 0x82C, 0xAE8, 0xC18, 0xC20, 0xC30, 0xC34, 0xC38) e **216 pontos de leitura**
  espalhados pelo código (`descobre_sitios_polo.py`; o resultado conferido contra o ORI fica em `polo_sitios.json`).
* Cada grupo tem uma **região** `[L, L+S)` com os mapas e eixos que o código lê a partir daquele ponteiro. A rotina copia a região
  inteira, uma vez por posição editável (mesmo layout relativo, mesmo alinhamento mod 4) + `0x40` bytes de margem. Posição 4 = fábrica
  = ponteiros zero = código original.
* **213 dos 216** pontos viram `j stub` (stub de 24 bytes: lê o ponteiro do grupo na RAM `0xD001F100 + 4*grupo`; 0 = `ld.a` original,
  ≠ 0 = usa a cópia). O ponto `0x8010D218` roda também a **rotina de estado**. Não trocados: `0x80091274` (usa o ponteiro como
  inteiro + índice dinâmico × 0xA4), `0x801384D4` e `0x80138576` (leem além da região). Eles continuam lendo o original.
* **Gatilho / trava**: byte em `0xD00090A4`, bits 7:6 → `01` = posição anterior, `10` = próxima; vale só na **borda** e com
  `*(0xD000A59A) & 8` (pedal do freio). Módulo 4. Posição ao ligar = 4 (fábrica; `--pos-inicial` muda).
* **Feedback**: enquanto o freio segue pressionado após uma troca, o valor mostrado em `0xD0008EF2` (copia do sinal de rotação do painel)
  vira `(posição+1)*2000`; solta o freio, volta ao normal (`--sem-feedback` desliga). Gancho de 4 bytes em `0x111340`.
* RAM: estado `0xD001F000` (+0 posição, +1 categoria anterior, +2 aviso, +4 cookie `'POL1'`), tabela `0xD001F100` (12 palavras).
  Flash (área de zeros do ORI): rotina de estado `0x1E3600`, feedback `0x1E3900`, stubs `0x1E3A00`, tabelas `0x1E5400`, cópias `0x1E6000..`.
* Registradores: os stubs só mexem no próprio `aD` (que o `ld.a` original também sobrescrevia); a rotina de estado e o feedback
  guardam e devolvem tudo o que usam (empilhando abaixo de `a10`), então não dependem de análise de liveness.

**Origem de cada coisa** (para ficar claro o que é nosso e o que foi observado):
código (rotinas, stubs, montagem, validação) é todo nosso. Os **tamanhos das regiões** S e os **endereços/significado dos sinais de
gatilho/trava/feedback** foram lidos comparando o ORI com a referência de terceiros do Polo (a referência copia as regiões com
esses espaçamentos e consulta esses bytes); conferimos que os acessos que o próprio código faz (`polo_sitios.json`: `min`/`max`)
ficam dentro das regiões copiadas.

### Validação (`valida_polo.py`, emulação Unicorn; `--ref` é opcional e usa o arquivo de terceiros só para comparar)

| Teste | Resultado |
|---|---|
| [1] 212 pontos de leitura × (ponteiro 0, ponteiro ≠ 0); registradores e pilha preservados | 424/424 |
| [2] rotina de estado vs modelo em Python (RAM zerada, suja, com estado preexistente); `a15`, tabela de 12 ponteiros, registradores | 9000/9000 |
| [3] feedback vs modelo (cookie ruim, freio solto/pressionado, aviso on/off) | 400/400 |
| [4] 36 cópias idênticas ao dado de fábrica; só área livre + 214 ganchos mudam | ok |
| [5] **função real** de interpolação 2-D do ORI (`0x8013A5A0`) pelo caminho do ponto `0x8010D218`, ORI × 4 posições | 160/160 iguais; cópia editada muda o resultado (20/20) |
| [6] teste cruzado: rotina de estado **e** feedback da referência × nossa (mesmas entradas aleatórias) | 6000 passos, 0 divergências (1273 trocas, 1835 avisos) |

### O que NÃO foi provado
Igual à Toro: nada em carro/bancada; premissa de RAM zerada antes da 1ª chamada da rotina de estado (ECC); gesto físico (pé no freio +
botão do piloto) só se confirma testando; **checksum não corrigido**; torque monitoring precisa acompanhar as edições.
Específico do Polo: **4 dos 10 limitadores de velocidade** (`Maximum vehicle speed`, os 4 escalares em `0x2044EC..0x2044F2`) são lidos
por um caminho que o motor não troca: o código em `0x80186950–0x801869F2` faz `ld.w d15,[a9]0x284` + deslocamento e guarda o
**endereço** num descritor em RAM (as outras 8 cargas `ld.w` desse tipo apontam para dados que não estão na lista). A referência de
terceiros também não troca essas cargas. Os outros 6 limitadores e o limitador de rotação passam pelos pontos trocados. Se precisar
desses 4 por posição, dá para trocar também as 12 cargas `ld.w` (próximo passo, a confirmar se a função roda a cada ciclo ou só na partida).
Além disso: 3 pontos de leitura não trocados (acima) e **2 eixos compartilhados** (`0x233902`, `0x2338B4`, usados por 7 mapas
de ignição) que o firmware lê fora das regiões → editar esses eixos vale para todas as posições (o CSV avisa no comentário).
O item `0x235F58` (192 B) fica na sobreposição das regiões `0xC20`/`0xC30`; é lido pelo ponteiro `0xC30` (`lea a4,[a4]0x14`), então
foi atribuído a ele.

```
python3 descobre_sitios_polo.py desmontagem_ghidra.txt "POLO ORIG.bin" polo_sitios.json     # só se mudar de software
python3 polo.py --ori "POLO ORIG.bin" --csv LISTA_POLO.csv --out saida/                      # bin + csv do WinOLS
python3 valida_polo.py "POLO ORIG.bin" saida/POLO_MULTIMAPA_PROPRIO.bin LISTA_POLO.csv [--ref REFERENCIA.bin]
```
