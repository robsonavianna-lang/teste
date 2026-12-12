# F30 (MEVD17.2.9) — busca do gatilho (freio + piloto)

Resultado curto: **freio e botões do piloto NÃO foram identificados** só pelo arquivo. O que foi provado, o que é provável e como fechar o resto está abaixo.

## Por que freio/piloto não aparecem no código
- Os sinais de barramento (PT-CAN/FlexRay) não são escritos pelo código TriCore: o código lê variáveis de RAM (`0xD0003xxx`) que nunca são gravadas por nenhuma instrução. Quem grava é o **PCP** (coprocessador de comunicação do TC1797), cujo programa não está nas regiões que desmontei. Por isso `0xD0003D5A` (velocidade, 68 leitores), `0xD0006384` etc. têm 0 escritas visíveis.
- Não há DBC público da F30 (só E8x/E9x). A F-series usa PT-CAN + FlexRay.
- O arquivo não tem nomes (nenhuma string de sinal).

## O que foi achado de concreto
### 1. Tabela de 667 sinais recebidos (`0x35C70–0x38C50` do arquivo)
Entrada de 0x28 bytes: `+0x00 ptr, +0x04 fn=0x8002E8D6, +0x08 flagvar, +0x0C 0xFFFF, +0x10 destino RAM, +0x14 {flags, bit inicial, tamanho, 0}, …`.
Lista completa em `saida/rx_destinos_f30.csv` (endereço RAM, bit inicial, tamanho). Serve para um datalog: o freio e o botão do piloto **estão** entre esses 667 destinos (ou nos 9 bits de fio abaixo).
Não há ID de mensagem na tabela, então não dá para dizer qual é qual sem observar o carro.

### 2. Entradas digitais ligadas por fio (rotina de amostragem em `0x803228FE`)
| Porta (bit) | Bit de RAM |
|---|---|
| `0xF0000D24` b0 | `0xD00014E8` b7 |
| `0xF0000D24` b2 | `0xD00014FB` b1 |
| `0xF0000D24` b3 | `0xD00014E0` b7 |
| `0xF0000D24` b15 | `0xD000155A` b3 |
| `0xF0001224` b14 | `0xD00014B0` b2 |
| `0xF0001224` b15 | `0xD0001544` b0 |
| `0xF0001324` b0 | `0xD00015A8` b0 |
| `0xF0001324` b5 | `0xD00014A4` b7 |
| função `0x800D3064` | `0xD0001582` b1 |
O freio (BLS/BLTS) pode estar aqui, mas nenhum consumidor prova qual. O grupo `0xD00014B0`b2 + `0xD0001544`b0 + `0xD00015A8`b0 é lido junto por uma função com checagem de plausibilidade e debounce (`0x802FFF42–0x80300478`) — padrão de interruptor duplo, mas **não provado** que seja o freio.

### 3. Variáveis de processo (base `a0 = 0xD00079D8`)
| Sinal | Endereço | Evidência | Confiança |
|---|---|---|---|
| Rotação | `0xD00000B2` | 140 mapas, eixo RPM | alta |
| Pedal | `0xD0009CF0` | comparado com 2 limiares de "pedal mínimo do launch control" (`0x18662C/0x186630`) e outro em `0x8018AF92` | média-alta |
| Velocidade | `0xD0003D5A` / `0xD0003D5E` | launch control só arma com `0xD0003D5A == 0` e compara `0xD0003D5E` com velocidade máxima; 68/77 leitores | média |
| Modo de condução (Eco/Comfort/Sport) | `0xD000ACE7` ← `0xD0003C4D` (sinal RX de 4 bits, bit 32 de um frame) | valor 0/1/2/3+ escolhe entre 4 entradas da tabela "escala de autonomia do display em modo SPORT" (`0x18D2BF`) | média |
| Status do DSC | `0xD000694D` (calculado de `0xD0003D12`) | usado pelo launch control ("via status do DSC") | média |
| Modo do câmbio | `0xD0006383` (de `0xD0006384` bits 2/3) | idem ("via modo do câmbio") | média |

## Caminhos para fechar
A. **Datalog** (o que realmente resolve): ler da ECU, ao vivo, os ~680 endereços de `saida/rx_destinos_f30.csv` + os 9 bits acima, enquanto você: (1) pisa e solta o freio 5×; (2) aperta cada botão do piloto 3×; (3) aperta o botão de modo de condução. Eu comparo os logs e o sinal que muda no instante certo é o gatilho. Precisa de uma ferramenta que leia RAM da MEVD17 (ETK/XCP, BDM, ou logger por OBD/ENET que aceite endereços).
B. **Gesto sem freio/piloto**, só com sinais já prováveis: ex. 3 toques no botão de modo de condução em ≤2 s com o carro parado (3 toques = ciclo completo, volta ao modo original). Depende de `0xD000ACE7` e `0xD0003D5A` estarem certos — também sem prova até haver um log.
C. A2L/DAMOS da MEVD17.2.9 (pago/de terceiros). Não vou procurar cópias não autorizadas.

## v2 — pontos já decididos
- 15 mapas têm dois endereços de referência (`início−4` e `início−2`): o stub da v2 precisa somar `alvo − base` ao ponteiro (o v1 usa o ponteiro puro; é inerte, então não há efeito hoje).
- Layout das posições 2–4: `posicoes_f30.py` (slots a partir de `0x3A6000`, 49 506 bytes por posição, termina em `0x3CA96C`).

## Atualização — pistas pelo launch control (análise só do arquivo)
O launch control de fábrica da F30 só arma com **pé no freio + acelerador acima de um limiar + carro parado**, então a função dele
(`0x80245D2C`) mostra quais variáveis o firmware usa para essas condições:

| Variável | O que é | Confiança |
|---|---|---|
| `0xD0009CF0` (int16, 4096 = 100 %) | **pedal do acelerador**: comparado direto com o mapa "Minimum pedal position for launch control" (`0x18662C` = 3276 = 80 %) | **alta** |
| `0xD00000B2` | rotação | alta |
| `0xD0003D5A` | velocidade (o launch control exige `== 0`) | média |
| `0xD0006908` bit0 (cópia do bit1 de `0xD0005935`) | **candidato a freio pressionado** (condição do launch control em câmbio automático; 23 leitores do bit1, vários junto com o bit2 = 2º contato?) | média-baixa |
| `0xD00058B4` bit0 | candidato a embreagem (o launch control usa no lugar do acima quando `[a0]-0x1089` ≠ 0, provável câmbio manual) | baixa |
| `0xD0009D2A` | temperatura (byte × 7,5 − 480, em 0,1 °C), não é freio | média |

`0xD0005935` não é escrito por nenhuma instrução TriCore desmontada e não está na tabela de 667 sinais RX: provavelmente vem do PCP.
Os botões do piloto continuam sem pista (na BMW o piloto automático costuma rodar no DSC, não na DME).
Gesto que dá para fazer **só com sinais de confiança alta**: ignição ligada, motor desligado (`rpm == 0`), N pisadas até o fundo no
acelerador escolhem a posição. Freio + piloto exige um datalog (caminho A acima).

## Montado (gesto 1)

O multimapa próprio da F30 foi montado com o gesto escolhido: ignição ligada, motor parado, 3/4/5/6 pisadas
até o fundo + pausa = P1/P2/P3/P4 (fábrica). Arquivos em `../bmw_proprio/`; motor em `../motor/bmw_f30.py`; detalhes e validação em
`../motor/MOTOR.md` (seção BMW).

## Correção importante — base `a0` errada (dez/2026)
A aplicação usa **`a0 = 0xD0009800`** (gravado em `0x800F7F4E` e `0x800F8000`), não `0xD00079D8` (esse é o valor do boot).
Prova: com `0xD0009800`, os acessos `[a0]` não se sobrepõem aos acessos absolutos (bloco `0xD0000018–0xD00015B3`), e só 1 de 7454 cai num endereço já acessado por ABS.
Por isso **todo endereço da tabela "Variáveis de processo" acima que veio de `[a0]` está deslocado em −0x1E28**. Índice refeito: `re/ramidx2.py` (14 506 endereços); anotador: `re/anota.py`.

| Sinal | Endereço corrigido | Evidência | Confiança |
|---|---|---|---|
| Velocidade | `0xD0005B82` (u16) | launch control exige `== 0`; função de modo usa histerese 2/5 (`0x18C244/0x18C246`); 75 acessos | média-alta |
| **Modo de condução usado pela DME** | `0xD00088A0` (byte) | índice da tabela de saltos `0x80055FF4` que escolhe os mapas: 0 = padrão (COMFORT), **1 = SPORT** (`0x1B1744`, "boost em SPORT"), **2 = ECO** (`0x1B1810`, "boost em ECO"), 3 = SPORT, 4–6 = outros. Igual no wastegate (`0x8005600C`→`0x1B2D1C` SPORT / `0x1B2E60` ECO) | **alta** |
| Candidato a freio antigo (`0xD0006908`) | `0xD0008730` bit0 = cópia de `0xD000775D` bit1 = `0xD0001565` bit5 | esse bit só é **ligado** (`0x803461F2`), por checagem de falha (`0x800879FE`) + entrada `0xD00014E8` b7 → é flag travada de diagnóstico, **não é o freio** | descartado |
| Candidato a embreagem antigo (`0xD00058B4`) | `0xD00076DC` bit0 = `(0xD0003DF5 & 0x22) == 2` | `0xD0003DF5` está na área de sinais de rede | baixa |

### Tabela de sinais de rede, revista
- São 667 entradas de `0x35C70` até `0x4AAEC` (não só até `0x38C50`). Ferramentas: `re/rxtab2.py`.
- A tabela mistura sinais **recebidos e enviados**: vários destinos são gravados pelo código (envio) e a maioria não tem nenhum leitor direto no código TriCore.
- Não há ID de mensagem: procurei IDs no formato do MultiCAN (`ID<<18`) e em tabelas de 16 bits; nada utilizável.
- Candidato fraco a alavanca do piloto: mensagem com CRC + contador + sinal de 3 bits em `0xD0003B5C` (bit 12) + 2 bits em `0xD0003AEF` (bit 16). O código em `0x8036198C` testa o valor de 3 bits `== 1 ou == 5`. **Sem prova.**

### Conclusão
- Botão **certo** só pelo arquivo: o **botão de modo de condução** (`0xD00088A0` muda a cada toque) + carro parado (`0xD0005B82 == 0`).
- **Freio e alavanca do piloto: só com datalog** no carro (caminho A acima).

## Montado (gesto 2 — botão de modo)
O bin da F30 agora troca de posição pelo **botão de modo de condução com o carro parado** (3/4/5/6 trocas = P1/P2/P3/P4),
com o gesto do pedal (motor desligado) mantido como reserva. Proteções: acelerador pisado ou carro andando zera a contagem;
trocas de/para o modo 3 (SPORT temporário automático) não contam; trocas com menos de 0,15 s entre elas são ruído.
Detalhes em `../motor/MOTOR.md` (seção BMW) e `../bmw_proprio/LEIA-ME.md`.

## Freio — segunda busca (dez/2026), com a0 corrigido
- **Entradas por fio:** todas as leituras de pino de entrada do código foram listadas (portas P1, P3, P6, P7, P8). Nenhuma tem cara de
  interruptor de freio duplo (BLS + BLTS, como na E90):
  - P1.0/P1.2/P1.3/P1.15, P6.14/P6.15, P7.0/P7.5 (rotina `0x803228FE`): o trio P6.14 + P6.15 + P7.0 é lido junto em
    `0x802FFF42..0x80300478`, mas junto com um sinal de rede de vários estados (`0xD0003BD6`) e saídas em `0xC00009A8` —
    parece diagnóstico/acionamento de componente, não freio;
  - P7.6 + P7.7 (`0xD0001229` b0/b1, rotina `0x80355278`): lidos como um número de 2 bits comparado com calibração e com
    debounce (`0x80304B06`) → parece código de variante/diagnóstico, não freio;
  - P3/P8 (`0x802FB6F0..`): sensores de rotação/fase.
- **Launch control:** com o a0 certo, a função `0x80245D2C` **não** olha o freio (no câmbio automático o freio do launch fica com o
  câmbio). `0xD001C320` é estado do próprio launch; `0xD000ADE4` b3 é checagem de código de variante.
- **Conclusão:** o freio chega pela **rede** (provavelmente do DSC), entre ~176 mensagens sem ID. Os sinais de rede são lidos
  por funções de conversão (ex.: `0x8036A702`, `0x80371472`, `0x8035D326`) que copiam para variáveis da aplicação; sem
  nomes nem IDs, não dá para dizer qual é o freio. Fecha com um log no carro (pisar/soltar o freio e ver qual muda).
