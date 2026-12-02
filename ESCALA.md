# Do piloto local à nuvem

## 1. Validar com alunos

Teste sessões offline, simulado e sugestões com um grupo pequeno. Acompanhe tempo até o primeiro áudio, retorno dos alunos, conclusão das sessões e problemas relatados. Defina como revisar materiais, registrar a fonte das questões reais e identificar as inéditas.

## 2. Atender vários concursos

Modele concursos, cargos, disciplinas, documentos, materiais e versões. Comece com importação assistida. Depois acrescente a busca diária no DOU e numa banca. Registre fonte, data e versão de cada edital e associe retificações ao concurso. Encaminhe mudanças para revisão e regenere apenas os materiais afetados.

## 3. Publicar o primeiro serviço

- Empacote o backend, a extração de PDF e o motor de áudio para Linux com dependências fixadas. Substitua caminhos locais por configuração.
- Comece com um backend web e HTTPS. Use PostgreSQL gerenciado para contas, progresso e catálogo, com backup e restauração testados.
- Guarde PDFs e áudios em armazenamento de objetos. Gere cada combinação de roteiro e voz uma vez e reaproveite o arquivo nos downloads.
- Use fila persistente e um processo separado para a busca de editais, OCR, Ollama e geração de áudio. Defina retentativas, limites e progresso para as tarefas demoradas.
- Defina responsável, retenção, canal para titulares e plano de incidentes. Antes do lançamento, implemente verificação de e-mail e recuperação de senha e revise segurança, acesso administrativo e privacidade.

## 4. Aumentar capacidade conforme a demanda

Meça tempo de resposta, idade da fila, erros, volume de downloads e custo por sessão gerada. Aumente os processos de geração se a fila crescer. Avalie uma CDN quando downloads de áudios dominarem o tráfego. Faça testes de carga com leituras, envios e downloads simultâneos.

[Implantação do FastAPI](https://fastapi.tiangolo.com/deployment/concepts/) · [Concorrência do PostgreSQL](https://www.postgresql.org/docs/current/mvcc-intro.html) · [Dados abertos da Imprensa Nacional](https://www.gov.br/imprensanacional/pt-br/acesso-a-informacao/dados-abertos)
