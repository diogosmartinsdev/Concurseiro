# Concurseiro

Aplicativo de estudo em áudio para concursos. O piloto cobre o cargo de Administrador do Edital INB 01/2026. Há três sessões, 15 questões inéditas comentadas, conteúdo programático e uma prova anterior da FGV com gabarito, indicada como material de outro concurso.

## Rodar no Windows

A instalação local usa C:\Programas\Concurseiro. Abra o PowerShell nessa pasta e execute `.\start.ps1`. Abra [o Concurseiro no navegador](http://localhost:8090/).

O padrão usa o Python, o motor de voz e os modelos já instalados em `C:\Programas\VoxPDF`. Se o VoxPDF estiver em outra pasta, use `-VoxPDF`. Se os PDFs forem movidos, passe `-Edital` e `-Retificacao` com os caminhos corretos. O piloto verifica se os arquivos são os dois PDFs de referência.

Selecione uma sessão e clique em **Preparar áudio**. Quando ficar pronto, você pode reproduzir ou baixar. O WAV baixado pode ser aberto no player do celular com o PC desligado. O mesmo pedido de áudio é reaproveitado ao usar a mesma voz e o mesmo roteiro.

Para acessar pelo celular na mesma rede Wi-Fi, use `.\start.ps1 -Lan -Ip 192.168.1.78`, substituindo pelo IPv4 atual do computador. Digite uma senha com pelo menos 12 caracteres e use o usuário `concurseiro` no navegador. Deixe o servidor rodando durante o acesso.

**Gerar reforço** usa o Ollama no mesmo computador e o modelo `qwen3:4b-instruct`. As três sessões e o áudio das aulas funcionam com as vozes do VoxPDF, mesmo com o Ollama fechado.

## Contas do piloto

Use **Criar conta de aluno** no primeiro acesso. Nome, e-mail e senha são necessários para o cadastro. O aplicativo registra o aceite dos termos e mantém o progresso separado por conta no navegador. Para trazer dados de antes do login, acesse **Meu perfil → Importar progresso anterior deste navegador**.

Na pasta do Concurseiro, execute `.\criar-admin.ps1` no PowerShell para criar o administrador. Use um e-mail diferente do cadastro de aluno e uma senha de 12 a 128 caracteres. Entre com a conta administrativa e abra **Administração** para ler ou excluir sugestões.

Em **Meu perfil**, você pode baixar os dados da conta e o progresso local. Alunos podem excluir a própria conta após confirmar a senha.

As variáveis `CONCURSEIRO_RESPONSAVEL` e `CONCURSEIRO_CONTATO_PRIVACIDADE` configuram a identificação e o contato exibidos no aviso de privacidade. Antes da publicação, revise os textos e o tratamento real com o responsável, incluindo finalidade, base legal, retenção, fornecedores e atendimento aos titulares.

## Sugestões dos alunos

Use **Enviar sugestão** no topo do aplicativo. A mensagem fica registrada no computador que roda o servidor. Para consultar as mais recentes, abra o PowerShell na pasta do Concurseiro e execute `.\ver-sugestoes.ps1`. Use `-Limite 100` para listar mais mensagens. O banco fica em `data/sugestoes.sqlite3`. A área **Administração** mostra as mensagens mais recentes e permite excluí-las. A mensagem não é vinculada ao ID da conta.

## Simulado INB

Selecione **Simulado INB** para responder 60 questões inéditas com quatro alternativas. A distribuição e os pesos seguem o item 10.2 do edital de nível superior. Português tem 10 questões de 3 pontos, Inglês tem 10 de 1 ponto, Normas tem 10 de 2 pontos e Específicos tem 30 de 3 pontos. O máximo é 150 pontos. A nota de 0 a 10 é a pontuação obtida dividida por 15.

As respostas, os acertos e a nota ficam no navegador. A primeira resposta de cada questão é registrada e libera o comentário. Em **Recomeçar tentativa**, você pode zerar suas respostas. Os materiais por tópico continuam disponíveis no leitor. No fim da revisão, **Abrir simulado completo** leva às 60 questões. Dentro de cada disciplina, role para responder às questões seguintes. No fim da lista, use **Próxima disciplina** ou **Ver pontuação**.

## Material por tópico

Abra **Conteúdo programático** e selecione um dos 23 itens. Cada item mostra explicação, exemplo, uma questão comentada e referências. O mesmo player prepara o áudio para ouvir ou baixar.

## Documentos do piloto

- O edital enviado e a primeira retificação são arquivados em `data/inb-01-2026/documentos` na primeira execução. A pasta de dados fica fora do Git.
- O conteúdo programático é extraído do Anexo I, página 39. A primeira retificação é lida por coluna e atualiza a formação para Administrador.
- A segunda retificação foi identificada na FGV e é referenciada por link. Ela altera os prazos de inscrição. [Documentos oficiais da INB na FGV](https://conhecimento.fgv.br/concurso/inb2026)
- A seleção dos três temas e os roteiros são editoriais. O Ollama é usado sob demanda para gerar um reforço adicional a partir da sessão.

O plano para atender vários concursos e publicar na nuvem está em [ESCALA.md](ESCALA.md).

## Busca de editais

Administradores consultam publicações de qualquer área em **Concursos → Inscrições abertas**. O aluno encontra o estudo do INB e os editais publicados pela Administração, agrupados por concurso. O servidor tenta atualizar a busca na inicialização e a cada 24 horas enquanto estiver rodando. Se uma fonte falhar, tenta novamente após uma hora e mostra a informação da última consulta disponível.

A busca consulta o DOU (Seção 3), o Diário Oficial do Pará, os diários municipais indexados pelo Querido Diário, Vunesp, IBFC, FGV, Cebraspe, Instituto AOCP, Fundatec, FCC e Cesgranrio. Também consulta Correios, Polícia Federal, TRF3, TJSP e as publicações da Fundação João Pinheiro e da FUNESP de Campo Grande.

Gran Cursos, Folha Dirigida do Qconcursos, PCI Concursos, Ache Concursos, Concursos no Brasil, Direção, Estratégia, Aprova, Edital Concursos Brasil e o portal de carreiras da Fundação Dom Cabral ajudam a localizar referências verificáveis. Para entrar na lista, um achado precisa apontar para uma página reconhecida da banca ou do órgão onde o aplicativo consiga confirmar as inscrições abertas. Resultados duplicados são reunidos pelo identificador da página oficial. A lista de fontes mostra os retornos que a aplicação conseguiu ler. A lista exibe apenas inscrições confirmadas em uma categoria oficial de inscrições abertas ou com prazo de inscrição verificável. Diários oficiais com publicações sem prazo confirmado não entram na lista.

Administradores podem atualizar a pesquisa e importar PDFs de até 25 MB. Quando o aplicativo identifica o PDF do edital na página da banca, **Importar e publicar PDF oficial** baixa o arquivo e o disponibiliza aos alunos. Nos demais casos use **Selecionar PDF do computador**, ou **Concursos → Importar PDF do computador** para um envio independente. Os arquivos são guardados em `data/editais/importados` e são disponibilizados aos alunos autenticados. O material do piloto INB continua disponível para estudo.

### Estudo por cargo

Ao importar um edital de abertura, o servidor enfileira a geração de aulas e questões no Ollama local com o modelo qwen3:4b-instruct. Na inicialização, a fila também verifica PDFs já publicados e retoma o que ficou pendente. Em **Concursos → Concursos disponíveis → Estudar por cargo**, escolha o cargo e acompanhe o progresso. Aulas concluídas aparecem durante a geração. O botão **Ouvir aula** prepara a narração com uma voz instalada no VoxPDF.

Os editais BANESTES nº 01/2027 e BANESCOR nº 02/2027 foram conferidos com oito e um cargos, respectivamente. Os simulados usam as quantidades e os pesos do quadro de provas. Para outros formatos, o sistema tenta extrair cargos e disciplinas com trechos verificáveis no PDF e gera treino por disciplina. PDFs digitalizados sem texto selecionável e anexos que o aplicativo não consegue interpretar aparecem para conferência. Retificações são arquivadas e precisam ser conferidas ao atualizar o conteúdo.

Para usar o modo rápido em máquinas com pouca memória de vídeo, baixe o modelo uma vez com `ollama pull qwen2.5:1.5b` e inicie com `.\start.ps1 -Rapido`. A fila usa o modelo menor para aulas e questões dos editais importados e reaproveita rascunhos e aulas concluídas. O modelo padrão continua disponível ao iniciar sem `-Rapido`.

O conteúdo gerado fica em `data/editais/estudos`. As questões são inéditas e o estudo gerado por IA deve ser conferido com o edital. Se o Ollama estiver desligado, a fila aguarda e tenta novamente.

### Certificações

Em **Certificações**, as trilhas financeiras têm capítulos com exemplos aplicados e 20 questões comentadas por trilha, com 21 no CFP®. CPA-10, CPA-20 e CEA ficam na seção de revisão histórica. O progresso dos simulados é salvo por conta no navegador. Os links oficiais incluem os programas e cadernos de exemplo da ANBIMA e o programa e formato do CFP®.

A **OAB** tem duas trilhas. A 1ª fase reúne 11 capítulos, 24 questões objetivas inéditas e links para provas e gabaritos. Na 2ª fase, selecione uma das sete áreas para treinar uma peça e quatro discursivas. Cada exercício tem roteiro de autoconferência e base legal. As respostas comentadas ficam recolhidas até o aluno abrir. Os cadernos oficiais e padrões de resposta da OAB estão disponíveis em links.

### Banestes · questões de Desenvolvimento de Sistemas

O cargo 04 tem questões inéditas em formatos observados nos [cadernos da FCC para TI do TRT-15](https://arquivos.qconcursos.com/prova/arquivo_prova/130403/fcc-2025-trt-15-regiao-sp-analista-judiciario-area-apoio-especializado-especialidade-tecnologia-da-informacao-prova.pdf) e do [TRT-6](https://arquivos.qconcursos.com/prova/arquivo_prova/128057/fcc-2025-trt-6-regiao-pe-analista-judiciario-area-apoio-especializado-especialidade-tecnologia-da-informacao-prova.pdf). Use os cadernos para calibrar tempo e estilo. Para escolher o conteúdo, consulte o Anexo IV do edital do cargo e confira as versões das normas e ferramentas. O [PCI Concursos](https://www.pciconcursos.com.br/provas/tecnologia-de-informacao/25) tem um índice de provas por área. Em bancos de questões, selecione FCC e filtre os tópicos do edital de Desenvolvimento de Sistemas.

### Treino diário do Banestes · Desenvolvimento de Sistemas

Abra **Estudar por cargo → Questões do dia · Cronograma Banestes TI** no edital do cargo 04. O cronograma vai de 09/12/2026 a 21/02/2027. A fila prepara as questões em blocos, grava o que já foi gerado e retoma dias pendentes quando o servidor volta a rodar. O dia da prova aparece apenas como lembrete. As respostas ficam separadas por conta e dia no navegador.

O padrão é o Ollama. Para usar o Gemini no treino diário da sua conta, abra **Minha conta → Meu perfil → Geração das questões**, cadastre a chave do [Google AI Studio](https://aistudio.google.com/apikey), marque a opção Gemini e salve. Cadastre a chave pelo endereço local do Concurseiro ou por HTTPS. No Windows, a chave fica protegida no SQLite e deve ser cadastrada de novo se o novo perfil de execução não puder abri-la. O Google recebe apenas o tema e as instruções de geração. Em falhas de conexão e limites temporários, o Ollama pode concluir o treino pessoal. As aulas e os simulados existentes mantêm suas configurações. O parâmetro `-GeminiQuestoes` continua disponível como configuração explícita para o treino compartilhado do servidor. Consulte os [limites e valores do Gemini](https://ai.google.dev/gemini-api/docs/pricing).
