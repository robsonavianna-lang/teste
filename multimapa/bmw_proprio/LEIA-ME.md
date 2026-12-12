# Multimapa PRÓPRIO — BMW 320i F30 (N20, Bosch MEVD17.2.9, SW 9VT9G40B, 4 MB)

Arquivos:

* `BMW_F30_MULTIMAPA_PROPRIO.bin`: o ORI da sua F30 com o multimapa habilitado (4 posições).
* `BMW_F30_MULTIMAPA_PROPRIO_WinOLS.csv`: a lista de mapas para o WinOLS. São 1251 linhas: 251 mapas × 4 posições, mais 247 mapas comuns.
* `relatorio_bmw_f30.json`: os detalhes técnicos (endereços, ganchos e sinais).

## Como usar

1. Abra o `.bin` no WinOLS e importe o `.csv`. As pastas são:
   * `F30\POSICAO 1`, `F30\POSICAO 2` e `F30\POSICAO 3`: cópias idênticas da fábrica, em endereços novos (a partir de `0x3A5000`). Edite aqui, à mão.
   * `F30\POSICAO 4 (fabrica)`: o mapa original. Não precisa editar.
   * `F30\COMUM (todas as posicoes)`: 247 mapas que **não** mudam com a posição. Editar aqui vale para as 4 posições.
2. **Para trocar de posição:**
   * Fique com a **ignição ligada e o motor desligado**.
   * Pise o acelerador **até o fundo** e solte. Repita até o número de pisadas da posição desejada.
   * Espere **2 segundos** sem mexer.

   | Pisadas | Posição |
   |---|---|
   | 3 | P1 |
   | 4 | P2 |
   | 5 | P3 |
   | 6 | P4 (fábrica) |

   Com 1, 2 ou 7 ou mais pisadas, nada muda. Segurar o pedal pisado por 5 s cancela a contagem.
   Com o motor girando (100 rpm ou mais), nada muda.
3. **Toda vez que a central liga, ela começa na P4 (fábrica).** Escolha a posição a cada partida, antes de dar a partida no motor.
4. Este carro não tem aviso no painel. **Dica para o primeiro teste:** na P1, baixe um limitador de torque, por exemplo
   `Engine torque limiter by gear`. O carro fica claramente mais fraco na P1 e volta ao normal na P4. Assim você confirma
   que a troca funciona sem nenhum risco.

## O que vai em cada pasta

* **Trocam com a posição (251 mapas):**
  * ignição (48);
  * comando de admissão e escape (52) e lift de válvula (12);
  * limitadores de torque (24) e pedido de torque (20);
  * wastegate (23), pressão do turbo (13) e carga de ar máxima (13);
  * pops and bangs (12), launch control (4), borboleta, injeção etc.
* **Comuns (247 mapas):**
  * **torque monitoring (40)**;
  * **limitadores de rotação (32)** e **de velocidade (26)**;
  * escapamento com válvula (24), detonação (15), bomba de alta (14), lambda (13) etc.

  Um mapa só pôde virar comutável quando **todos** os pontos do código que o leem puderam ser desviados com segurança. Os outros ficaram comuns.

## Avisos importantes (leia)

* **Nada foi testado em carro nem em bancada.** Os testes foram só em emulação do processador (Unicorn): 394 pontos de leitura,
  12.000 passos do gesto, 10 cenários de pisadas, a rotina de partida e as leituras reais dos mapas. Teste primeiro na
  **bancada**, com um jeito de regravar.
* **Corrija o checksum** (WinOLS ou ferramenta de gravação) antes de gravar. O arquivo muda cerca de 162 KB.
* O **torque monitoring é comum** às 4 posições. Se você subir torque ou carga numa posição, ajuste o torque monitoring na pasta
  COMUM (vale para todas). Senão a central corta ou acende falha.
* **Sinais usados pelo gesto:**
  * pedal em `0xD0009CF0`: 4096 = 100 %. Confirmado pelo mapa de launch control (80 % = 3276).
  * rotação em `0xD00000B2`: 1 rpm/bit. Confirmado pelo eixo de um mapa (700, 1000, 1500… rpm).
  * relógio STM a 90 MHz: o próprio firmware usa essa conta.

  A rotina roda logo depois que o firmware grava o pedal, em `0x8036A130`. Só o teste na bancada confirma que essa função
  roda com a ignição ligada e o motor parado, o que é o esperado.
* **Partida:** o startup original **não** zera a faixa de RAM usada pelo multimapa. Por isso o bin tem uma rotina nossa que zera
  essa RAM a cada partida, antes de qualquer tarefa (gancho em `0x800F8126`).
* Todos os pontos que leem os 251 mapas foram desviados: 380 pelo início do mapa e mais 14 que leem o meio do mapa ou montam o
  endereço em registrador de dados. A garantia vale para o que a análise estática acha. Se algum mapa não mudar no carro,
  me avise o nome que eu procuro o ponto que faltou.
