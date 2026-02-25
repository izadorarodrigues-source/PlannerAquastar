# Aquastar Projetos

Plataforma de gestão de projetos para equipes pequenas (2-10 pessoas), inspirada em Asana/ClickUp.

## Funcionalidades implementadas

- Login e cadastro de usuários.
- Banco de dados SQLite integrado.
- Criação de projetos com membros por e-mail.
- Criação de tarefas com prioridade, prazo, responsáveis, tags e datas de cronograma.
- Visualizações por projeto:
  - Kanban com arrastar e soltar (A fazer, Em progresso, Concluído).
  - Lista de tarefas.
  - Cronograma simples.
  - Dashboard com gráfico de status (Chart.js).
- Sistema de comentários com campo para referência de e-mail.
- Upload e download de anexos por tarefa.
- Rotina automática diária de detecção de tarefas atrasadas e envio de notificação por e-mail.

## Rodando localmente

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Acesse: `http://localhost:5000`

## E-mail (produção)

Configure variáveis de ambiente:

- `SMTP_HOST`
- `SMTP_PORT` (padrão 587)
- `SMTP_USER`
- `SMTP_PASS`
- `SMTP_FROM`

Sem SMTP configurado, o sistema usa modo mock e imprime notificações no console.

## Cores da marca aplicadas

- Primária: `#2560a6`
- Branco: `#ffffff`
- Cinzas: `#b2b2b2`, `#b5b5b5`
