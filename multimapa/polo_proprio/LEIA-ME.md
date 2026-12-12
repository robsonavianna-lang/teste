# Multimapa PRÓPRIO — Polo 1.0 TSI (SW 10SW025758, 2,5 MB)

Dois arquivos prontos:

* `POLO_MULTIMAPA_PROPRIO.bin` — o ORI do seu Polo com o multimapa habilitado (4 posições).
* `POLO_MULTIMAPA_PROPRIO_WinOLS.csv` — lista de mapas para importar no WinOLS (236 linhas = 59 mapas × 4 posições).

## Como usar

1. Abra o `.bin` no WinOLS e importe o `.csv` (pastas `POLO\POSICAO 1`, `2`, `3` e `4 (fabrica)`).
2. **POSICAO 1, 2 e 3** são cópias idênticas do mapa de fábrica, nos endereços novos (a partir de `0x1E6000`). Edite aí, à mão.
   **POSICAO 4 (fabrica)** é o mapa original — não precisa editar.
3. O carro liga na **posição 4 (fábrica)**.
4. Troca de posição (o gesto que a referência do Polo usa): **pé no freio + botão do piloto automático**.
   Um grupo de estados do botão avança (1→2→3→4→1…) e o outro volta uma posição. Vale só na borda (apertou) e só com o
   freio pressionado. **Qual botão físico é qual** só o teste no carro mostra. Com o freio ainda pressionado, o conta-giros do
   painel mostra por um instante **posição × 2000 rpm** (2000/4000/6000/8000) para você ver em que posição está
   (`--sem-feedback` gera sem isso).

## O que o motor faz

Troca, em tempo de execução, o ponteiro de cada um dos **12 grupos de mapas** do firmware: 213 dos 216 pontos de leitura foram
desviados para um stub que lê o ponteiro da RAM (0 = original, ≠ 0 = cópia da posição). Código 100% nosso (`../motor/polo.py`).
Detalhes técnicos, validação e limites em `../motor/MOTOR.md`.

## Avisos importantes (leia)

* **Nada foi testado em carro nem em bancada.** Só emulação do código TriCore (Unicorn): rotinas (inclusive a de partida), 212 stubs, função real de
  interpolação do ORI e comparação com a rotina da referência (6000 passos iguais). Teste primeiro na **bancada**, com meio de regravar.
* **Corrija o checksum** (WinOLS/ferramenta de gravação) antes de gravar — o arquivo muda ~45 KB.
* O **gesto e os sinais** (byte `0xD00090A4` dos botões, bit 3 de `0xD000A59A` = freio) foram lidos do que a referência consulta;
  nossa rotina reproduz o mesmo comportamento, mas só o teste no carro confirma no seu Polo.
* **Partida (corrigido nesta versão):** o startup original do Bosch **não** zera a faixa de RAM onde o multimapa guarda a tabela
  (descoberto ao montar a BMW — os 3 carros têm o mesmo startup). Agora o bin tem uma rotina nossa que zera essa RAM em toda
  partida, antes de qualquer tarefa (gancho em `0x80140AE4`). Testado em emulação com lixo na RAM. O CSV não mudou.
* Ao editar as posições 1–3, o **torque monitoring** e demais limitadores precisam acompanhar.
* **Limitador de velocidade:** dos 10 mapas `Maximum vehicle speed`, **4** (os escalares em `0x2044EC..0x2044F2`, POSICAO 1–3 = cópias)
  são lidos por um caminho de inicialização que este motor ainda **não** troca (a referência de terceiros também não). Os outros 6 e o
  limitador de rotação (`Maximum RPM limiter`) são trocados normalmente. Se o seu objetivo é velocidade máxima, me avise que eu estendo.
* Limites conhecidos: 3 pontos de leitura continuam lendo o mapa original (`0x80091274`, `0x801384D4`, `0x80138576`);
  2 eixos de ignição (`0x233902` e `0x2338B4`, usados por 7 mapas) são **compartilhados** por todas as posições (o CSV avisa no comentário).
