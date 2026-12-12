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
2. **Para trocar de posição — botão de modo de condução (jeito principal):**
   * **Carro parado** (velocidade zero) e **pé fora do acelerador**. Pode ser com o motor ligado, em P ou em D com o pé no freio.
   * Aperte o botão de modo (SPORT / COMFORT / ECO PRO, no console) **alternando para cima e para baixo**.
     Cada troca de modo conta 1. Deixe pelo menos meio segundo entre os toques.
   * Espere **3 segundos** sem mexer. A posição é aplicada 2 s depois da última troca.

   | Trocas de modo | Posição |
   |---|---|
   | 3 | P1 |
   | 4 | P2 |
   | 5 | P3 |
   | 6 | P4 (fábrica) |

   * 1 ou 2 trocas não mudam nada: o uso normal do botão continua igual.
   * 7 ou mais trocas também não mudam nada (serve para "desistir" no meio).
   * Carro andando ou acelerador pisado zera a contagem.
   * Trocas muito rápidas (menos de 0,15 s) são tratadas como ruído e zeram a contagem.
   * O modo de condução muda junto, é claro. Depois de escolher a posição, ajuste o modo que você quer com 1 ou 2 toques
     (isso não mexe na posição).

   **Jeito reserva — pedal com o motor desligado** (continua funcionando igual à versão anterior):
   ignição ligada, motor desligado, pise o acelerador **até o fundo** e solte; 3/4/5/6 pisadas + 2 s de pausa = P1/P2/P3/P4.
   Segurar o pedal pisado por 5 s cancela. Com o motor girando, esse jeito não conta.
3. **Toda vez que a central liga, ela começa na P4 (fábrica).** Escolha a posição a cada vez que ligar o carro
   (com o botão de modo, parado, ou pelo pedal antes de dar a partida).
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
  12.000 passos dos gestos, 15 cenários do botão de modo, 10 cenários de pisadas, a rotina de partida e as leituras reais dos mapas. Teste primeiro na
  **bancada**, com um jeito de regravar.
* **Corrija o checksum** (WinOLS ou ferramenta de gravação) antes de gravar. O arquivo muda cerca de 162 KB.
* O **torque monitoring é comum** às 4 posições. Se você subir torque ou carga numa posição, ajuste o torque monitoring na pasta
  COMUM (vale para todas). Senão a central corta ou acende falha.
* **Sinais usados pelos gestos** (achados no próprio arquivo; nenhum foi conferido no carro ainda):
  * **modo de condução** em `0xD00088A0`: é a variável que a central usa para escolher os mapas de SPORT e de ECO
    ("boost em SPORT" / "boost em ECO", wastegate SPORT/ECO). 0 = padrão (COMFORT), 1 = SPORT, 2 = ECO.
    O valor **3** é um SPORT temporário que a central liga sozinha numa pisada rápida no acelerador: trocas de/para 3 **não contam**.
  * **velocidade** em `0xD0005B82`: o launch control de fábrica só arma com ela em zero.
  * pedal em `0xD0009CF0`: 4096 = 100 %. Confirmado pelo mapa de launch control (80 % = 3276).
  * rotação em `0xD00000B2`: 1 rpm/bit. Confirmado pelo eixo de um mapa (700, 1000, 1500… rpm).
  * relógio STM a 90 MHz: o próprio firmware usa essa conta.

  A rotina roda logo depois que o firmware grava o pedal, em `0x8036A130`. **O que só a bancada/carro confirma:**
  (1) se o modo muda nessa variável a cada toque do botão; (2) se isso acontece também com o motor desligado. Se o botão não
  funcionar com o motor desligado, faça com o motor ligado e o carro parado. Se não funcionar de jeito nenhum, use o pedal
  (reserva) e me avise.
* **Freio e botões do piloto automático** ficaram de fora: o arquivo não mostra qual sinal é qual. Para isso precisa de um
  registro (log) no carro. Detalhes em `../bmw/GATILHO_F30.md`.
* **Partida:** o startup original **não** zera a faixa de RAM usada pelo multimapa. Por isso o bin tem uma rotina nossa que zera
  essa RAM a cada partida, antes de qualquer tarefa (gancho em `0x800F8126`).
* Todos os pontos que leem os 251 mapas foram desviados: 380 pelo início do mapa e mais 14 que leem o meio do mapa ou montam o
  endereço em registrador de dados. A garantia vale para o que a análise estática acha. Se algum mapa não mudar no carro,
  me avise o nome que eu procuro o ponto que faltou.
