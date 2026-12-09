const $ = id => document.getElementById(id)
const esc = value => String(value).replace(/[&<>"']/g, char => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
})[char])
const url = (href, label) => '<a target="_blank" rel="noopener" href="' + esc(href) + '">' + esc(label) + '</a>'
let account, legalVersion, authMode = 'login', reauthPending = false
const scopedKey = key => 'concurseiro-conta-' + account.id + ':' + key
const storage = {
  get(key) { try { return account ? localStorage.getItem(scopedKey(key)) : null } catch { return null } },
  set(key, value) { try { if (account) localStorage.setItem(scopedKey(key), value) } catch { /* private mode */ } },
}
let contest, selected, audioRequest, reinforcement, track, answers, activeGroup
const scoreFormatter = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 2 })
const extra = new Map()
const audio = $('audio')

function isConnectionError(error) {
  return error instanceof TypeError || error.name === 'TimeoutError' || [502, 503, 504].includes(error.status)
}

async function api(path, data, signal) {
  if (data === undefined && !signal) signal = AbortSignal.timeout(15000)
  const response = await fetch('/api' + path, data === undefined ? { signal } : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data), signal,
  })
  if (!response.ok) {
    if (response.status === 401 && account &&
        !['/auth/login', '/auth/register', '/auth/session'].includes(path) && !reauthPending) {
      reauthPending = true
      pausePendingWork()
      window.location.reload()
    }
    const issue = await response.json().catch(() => null)
    const error = new Error(typeof issue?.detail === 'string' ? issue.detail : 'Erro ao acessar o servidor.')
    error.status = response.status
    throw error
  }
  return response.json()
}

function notice(text = '') {
  $('notice').hidden = !text
  $('notice').textContent = text
}

function showLesson(id, focus = false) {
  selected = (id === 'simulado-inb' ? contest.simulado : null)
    || contest.materials.find(item => item.id === id)
    || contest.lessons.find(item => item.id === id) || contest.lessons[0]
  const isMock = selected.id === 'simulado-inb'
  const isTopic = Boolean(selected.number)
  $('open-mock').setAttribute('aria-current', String(isMock))
  $('player-panel').hidden = $('transcript-panel').hidden = $('reinforcement-panel').hidden = isMock
  if (isTopic) $('topic-list-panel').open = true
  $('transcript-panel').open = isTopic
  $('transcript-label').textContent = isTopic ? 'Ler o material de estudo' : 'Ler o roteiro'
  storage.set('trajeto-aula', selected.id)
  audioRequest?.abort()
  reinforcement?.abort()
  audio.pause()
  audio.removeAttribute('src')
  audio.load()
  track = undefined
  audio.hidden = $('download').hidden = $('progress').hidden = true
  $('generate').disabled = !contest.voices.length
  $('extra').disabled = false
  $('extra-audio').disabled = !contest.voices.length
  $('extra-audio').hidden = !extra.has(selected.id)
  $('extra-text').textContent = extra.get(selected.id) || ''
  notice(contest.voices.length ? '' : 'Instale uma voz no VoxPDF para preparar a narração.')
  $('lessons').innerHTML = contest.lessons.map((lesson, index) =>
    '<button class="navbtn" data-lesson="' + esc(lesson.id) + '" aria-current="' +
    (lesson.id === selected.id) + '"><small>Sessão ' + (index + 1) + '</small>' + esc(lesson.title) + '</button>'
  ).join('')
  $('lesson').innerHTML = '<p class="meta">' + esc(selected.topic) +
    (isMock ? ' · Item 10.2 do edital' : ' · Anexo I, p. 39') +
    '</p><h2 id="lesson-title" tabindex="-1">' + esc(selected.title) +
    '</h2><p class="sub">' + esc(selected.subtitle) + '</p>'
  const paragraphsHtml = paragraphs => paragraphs.map(paragraph => '<p>' + esc(paragraph) + '</p>').join('')
  $('transcript').innerHTML = (selected.sections
    ? selected.sections.map(section => '<section class="material-section"><h3>' + esc(section.title) + '</h3>' +
      paragraphsHtml(section.paragraphs) + '</section>').join('')
    : paragraphsHtml(selected.paragraphs))
    + (isTopic ? '<p><strong>Para revisar</strong><br>' + esc(selected.recap) + '</p>' : '')
  $('material-sources').innerHTML = selected.sources ? '<p><strong>Fontes para consulta</strong></p><ul>' +
    selected.sources.map(source => '<li>' + url(source.url, source.title) + '</li>').join('') + '</ul>' : ''
  $('topics').querySelectorAll('[data-topic]').forEach(button =>
    button.setAttribute('aria-current', String(button.dataset.topic === selected.id)))
  if (focus) {
    $('lesson-title').focus({ preventScroll: true })
    $('lesson-title').scrollIntoView({ block: 'start' })
  }
  answers = loadAnswers(selected)
  activeGroup = isMock
    ? (selected.questions.find((_, index) => answers[index] === null)?.group || contest.mock[0].id)
    : null
  renderQuiz()
}

$('lessons').addEventListener('click', event => {
  const button = event.target.closest('[data-lesson]')
  if (button) showLesson(button.dataset.lesson, true)
})
$('topics').addEventListener('click', event => {
  const button = event.target.closest('[data-topic]')
  if (button) showLesson(button.dataset.topic, true)
})
function answerKey(item) {
  return 'concurseiro-respostas-v1-' + item.id
}

function loadAnswers(item) {
  let saved
  try { saved = JSON.parse(storage.get(answerKey(item))) } catch { /* discard invalid storage */ }
  return item.questions.map((question, index) => {
    const choice = Array.isArray(saved) ? saved[index] : null
    return Number.isInteger(choice) && choice >= 0 && choice < question.options.length ? choice : null
  })
}

function calculateScore(questions, choices) {
  return questions.reduce((result, question, index) => {
    const weight = question.weight ?? 1
    result.maximum += weight
    if (choices[index] != null) result.answered += 1
    if (choices[index] === question.answer) {
      result.correct += 1
      result.points += weight
    }
    return result
  }, { answered: 0, correct: 0, points: 0, maximum: 0 })
}

function updateScore() {
  const count = selected.questions.length
  if (!count) return
  const result = calculateScore(selected.questions, answers)
  const note = scoreFormatter.format(10 * result.points / result.maximum)
  const complete = result.answered === count
  const label = activeGroup
    ? (complete ? 'Nota final do simulado' : 'Nota parcial do simulado')
    : (complete ? 'Nota da revisão' : 'Nota parcial da revisão')
  $('quiz-score').innerHTML = '<strong>' + label + ' ' + note + ' / 10</strong>' +
    '<span>' + result.correct + ' de ' + count + ' acertos · ' + result.answered + ' de ' + count + ' respondidas</span>' +
    (activeGroup ? '<span>' + result.points + ' / ' + result.maximum + ' pontos pelos pesos do edital</span>' : '')
  $('reset-quiz').hidden = !result.answered
}

function feedbackHtml(question, choice) {
  if (choice === null) return ''
  const details = esc((choice === question.answer ? 'Correto. ' : 'Resposta incorreta. Resposta certa: ' + 'ABCD'[question.answer] + '. ') +
    question.explanation)
  return '<p>' + details + '</p>' +
    (question.source ? url(question.source.url, question.source.title) : '') +
    (question.topic ? '<button type="button" data-review-topic="' + question.topic + '">Revisar item ' + question.topic + '</button>' : '')
}

function markAnswer(container, question, choice) {
  container.querySelectorAll('.option').forEach(option => {
    const index = Number(option.dataset.choice)
    option.disabled = true
    option.setAttribute('aria-pressed', String(index === choice))
    option.classList.toggle('is-correct', index === question.answer)
    option.classList.toggle('is-incorrect', index === choice && choice !== question.answer)
  })
  const feedback = container.querySelector('.feedback')
  feedback.innerHTML = feedbackHtml(question, choice)
  feedback.hidden = false
  feedback.focus()
}

function renderQuiz() {
  const isMock = Boolean(activeGroup)
  $('questions-title').textContent = isMock ? 'Questões do simulado' : 'Questões de revisão'
  $('quiz-open-full').hidden = isMock
  if (!isMock) $('quiz-open-full').textContent = 'Abrir simulado completo · ' + contest.simulado.questions.length + ' questões'
  const groupIndex = contest.mock.findIndex(group => group.id === activeGroup)
  const next = contest.mock[groupIndex + 1]
  $('quiz-range').hidden = !isMock
  $('quiz-next').hidden = !isMock
  if (isMock) {
    const start = contest.mock.slice(0, groupIndex).reduce((sum, group) => sum + group.questions.length, 0) + 1
    const end = start + contest.mock[groupIndex].questions.length - 1
    $('quiz-range').textContent = 'Questões ' + start + ' a ' + end + ' de ' + selected.questions.length
    $('quiz-next').dataset.group = next?.id ?? ''
    $('quiz-next').textContent = next ? 'Próxima disciplina: ' + next.label : 'Ver pontuação'
  }
  const tabs = $('quiz-groups')
  tabs.hidden = !isMock
  tabs.innerHTML = activeGroup ? contest.mock.map(group =>
    '<button type="button" aria-pressed="' + (group.id === activeGroup) + '" data-group="' + group.id + '">' +
    esc(group.label) + ' (' + group.questions.length + ')</button>'
  ).join('') : ''
  $('questions').innerHTML = selected.questions.map((question, index) => {
    if (activeGroup && question.group !== activeGroup) return ''
    const choice = answers[index]
    const answered = choice !== null
    return '<div class="question"><p><strong>' + (index + 1) + '.</strong> ' + esc(question.prompt) + '</p>' +
      '<div class="options">' + question.options.map((option, optionIndex) => {
        const tone = answered && optionIndex === question.answer ? ' is-correct'
          : answered && optionIndex === choice ? ' is-incorrect' : ''
        return '<button type="button" class="option' + tone + '" aria-pressed="' + (choice === optionIndex) +
          '" data-question="' + index + '" data-choice="' + optionIndex + '"' + (answered ? ' disabled' : '') + '>' +
          'ABCD'[optionIndex] + '. ' + esc(option) + '</button>'
      }).join('') + '</div><div class="feedback" role="status" tabindex="-1"' +
      (answered ? '' : ' hidden') + '>' + feedbackHtml(question, choice) + '</div></div>'
  }).join('')
  updateScore()
}

function openFullMock() {
  showLesson('simulado-inb')
  $('questions-title').focus({ preventScroll: true })
  $('questions-title').scrollIntoView({ block: 'start' })
}

$('open-mock').addEventListener('click', openFullMock)
$('quiz-open-full').addEventListener('click', openFullMock)
$('quiz-next').addEventListener('click', event => {
  const nextGroup = event.currentTarget.dataset.group
  if (!nextGroup) {
    focusQuizElement('quiz-score')
    return
  }
  activeGroup = nextGroup
  renderQuiz()
  focusQuizElement('questions-title')
})
$('quiz-groups').addEventListener('click', event => {
  const button = event.target.closest('[data-group]')
  if (!button || button.dataset.group === activeGroup) return
  activeGroup = button.dataset.group
  renderQuiz()
  $('quiz-groups').querySelector('[aria-pressed="true"]')?.focus()
})
$('reset-quiz').addEventListener('click', () => {
  if (!window.confirm('Zerar as respostas desta tentativa?')) return
  answers = selected.questions.map(() => null)
  storage.set(answerKey(selected), JSON.stringify(answers))
  renderQuiz()
})
function focusQuizElement(id) {
  const element = $(id)
  element?.focus({ preventScroll: true })
  element?.scrollIntoView({ block: 'start' })
}

$('questions').addEventListener('click', event => {
  const review = event.target.closest('[data-review-topic]')
  if (review) {
    showLesson('tema-' + review.dataset.reviewTopic, true)
    return
  }
  const button = event.target.closest('[data-choice]')
  if (!button) return
  const index = Number(button.dataset.question)
  const choice = Number(button.dataset.choice)
  const question = selected.questions[index]
  if (!question || answers[index] !== null || !Number.isInteger(choice) || choice < 0 || choice >= question.options.length) return
  answers[index] = choice
  storage.set(answerKey(selected), JSON.stringify(answers))
  markAnswer(button.closest('.question'), question, choice)
  updateScore()
})

async function prepare(variant) {
  audioRequest?.abort()
  const ctrl = new AbortController()
  audioRequest = ctrl
  const id = selected.id
  $('generate').disabled = $('extra-audio').disabled = true
  $('progress').hidden = false
  $('progress').removeAttribute('value')
  notice('Preparando a narração…')
  try {
    let job = await api('/aulas/' + id + '/audio', { voice: $('voices').value, variant }, ctrl.signal)
    while (!ctrl.signal.aborted && job.state !== 'ready') {
      if (job.state === 'failed') throw new Error(job.error)
      if (job.total) {
        $('progress').max = job.total
        $('progress').value = job.done
        notice('Preparando a narração: ' + job.done + ' de ' + job.total + ' partes.')
      }
      await new Promise(resolve => setTimeout(resolve, 800))
      job = await api('/audio/' + job.key, undefined, ctrl.signal)
    }
    if (ctrl.signal.aborted) return
    track = job.key
    const path = '/api/audio/' + job.key + '/arquivo'
    audio.src = path
    audio.hidden = $('download').hidden = false
    $('download').href = path + '?download=true'
    $('progress').hidden = true
    notice('Áudio pronto. Toque em Reproduzir ou baixe para ouvir offline.')
  } catch (error) {
    if (!ctrl.signal.aborted) notice(error.message)
  } finally {
    if (!ctrl.signal.aborted) {
      $('progress').hidden = true
      $('generate').disabled = $('extra-audio').disabled = false
    }
  }
}

audio.addEventListener('loadedmetadata', () => {
  const time = Number(storage.get('trajeto-audio-' + track))
  if (track && time > 0 && time < audio.duration - 3) audio.currentTime = time
})
audio.addEventListener('timeupdate', () => {
  if (track) storage.set('trajeto-audio-' + track, String(audio.currentTime))
})
audio.addEventListener('ended', () => {
  if (!track) return
  storage.set('trajeto-audio-' + track, '0')
  notice('Sessão concluída.')
})
audio.addEventListener('play', () => {
  if (!('mediaSession' in navigator) || typeof MediaMetadata === 'undefined') return
  navigator.mediaSession.metadata = new MediaMetadata({ title: selected.title, artist: 'Concurseiro · INB', album: 'Administrador' })
})
$('generate').addEventListener('click', () => void prepare('normal'))
$('extra-audio').addEventListener('click', () => void prepare('reforco'))
$('extra').addEventListener('click', async () => {
  reinforcement?.abort()
  const ctrl = new AbortController()
  reinforcement = ctrl
  const id = selected.id
  $('extra').disabled = true
  $('extra-text').textContent = 'O Ollama está preparando o reforço…'
  try {
    const item = await api('/aulas/' + id + '/reforco', {}, ctrl.signal)
    extra.set(id, item.text)
    if (!ctrl.signal.aborted) {
      $('extra-text').textContent = item.text
      $('extra-audio').hidden = false
    }
  } catch (error) {
    if (!ctrl.signal.aborted) $('extra-text').textContent = error.message
  } finally {
    if (!ctrl.signal.aborted) $('extra').disabled = false
  }
})

$('suggestion-form').addEventListener('submit', async event => {
  event.preventDefault()
  const field = $('suggestion-message')
  const button = $('suggestion-submit')
  const status = $('suggestion-status')
  if (button.disabled) return
  const message = field.value.trim()
  status.hidden = false
  if (message.length < 5) {
    status.dataset.error = 'true'
    status.textContent = 'Escreva pelo menos 5 caracteres.'
    field.focus()
    return
  }
  button.disabled = true
  status.dataset.error = 'false'
  status.textContent = 'Enviando sugestão…'
  try {
    const result = await api('/sugestoes', { message })
    if (field.value.trim() === message) field.value = ''
    status.textContent = result.message
  } catch (error) {
    status.dataset.error = 'true'
    status.textContent = error.message
  } finally {
    button.disabled = false
  }
})

async function init() {
  try {
    contest = await api('/concurso')
    contest.simulado = {
      id: 'simulado-inb', topic: 'Administrador · Questões inéditas',
      title: 'Simulado INB',
      subtitle: 'Responda por disciplina. A correção mostra o comentário e soma a pontuação conforme o edital.',
      paragraphs: [],
      questions: contest.mock.flatMap(group => group.questions.map(question => ({
        ...question, weight: group.weight, group: group.id,
      }))),
    }
    $('contest').textContent = contest.name + ' · ' + contest.board
    $('role').textContent = contest.role
    $('position').textContent = contest.exam
    $('official').href = contest.official
    $('voices').innerHTML = contest.voices.map(voice => '<option value="' + esc(voice.id) + '">' + esc(voice.name) + '</option>').join('')
    $('sources').innerHTML = '<p><strong>Formação após a 1ª retificação</strong><br>' + esc(contest.requirement) +
      '</p><p>' + esc(contest.registrations) + '</p><ul>' +
      contest.sources.map(source => '<li>' + url(source.url, source.title) + '</li>').join('') + '</ul>' +
      '<p>A prova do nível superior soma 150 pontos. ' + contest.weights.map(([label, count, points]) =>
      esc(label) + ': ' + count + ' questões, ' + points + ' pontos').join(' · ') + '.</p>'
    $('topics').innerHTML = contest.materials.map(topic => '<li><button type="button" class="topic-button" data-topic="' +
      esc(topic.id) + '" aria-current="false">' + esc(topic.title) + '</button></li>').join('')
    $('previous').innerHTML = '<p>Prova de outro concurso, para praticar temas de Administração.</p><p>' +
      url(contest.previous.url, contest.previous.title) + '<br>' + url(contest.previous.answers, 'Gabarito definitivo · tipo 1') + '</p><ul>' +
      contest.previous.selected.map(item => '<li>' + url(contest.previous.url + '#page=' + item.page,
        'Questão ' + item.number + ' · ' + item.topic) + ' <small>Gabarito: ' + esc(item.answer) + '</small></li>').join('') + '</ul>'
    showLesson(storage.get('trajeto-aula'))
    $('loading').hidden = true
    $('app').hidden = false
    showWorkspace()
  } catch (error) {
    if (isConnectionError(error) && account) {
      const pendingAccount = account
      $('loading').textContent = 'Conexão interrompida. Reconectando automaticamente…'
      setTimeout(() => { if (account === pendingAccount) void init() }, 5000)
    } else $('loading').textContent = error.message
  }
}
function setStatus(id, message = '', failed = false) {
  const status = $(id)
  status.hidden = !message
  status.textContent = message
  status.dataset.error = String(failed)
}

function storageKeys() {
  return Object.keys(localStorage)
}

function legacyProgress() {
  try { return storageKeys().filter(key => /^(trajeto-aula$|trajeto-audio-|concurseiro-respostas-v1-)/.test(key)) }
  catch { return [] }
}

function localProgress() {
  const prefix = 'concurseiro-conta-' + account.id + ':'
  try {
    return Object.fromEntries(storageKeys().filter(key => key.startsWith(prefix)).map(key => [
      key.slice(prefix.length), localStorage.getItem(key),
    ]))
  } catch { return {} }
}

function setAuthMode(mode) {
  authMode = mode
  const registering = mode === 'register'
  document.querySelectorAll('[data-auth-mode]').forEach(button =>
    button.setAttribute('aria-pressed', String(button.dataset.authMode === mode)))
  $('auth-name-field').hidden = $('auth-accepted-field').hidden = !registering
  $('auth-name').required = $('auth-accepted').required = registering
  $('auth-password').autocomplete = registering ? 'new-password' : 'current-password'
  $('auth-submit').textContent = registering ? 'Criar conta' : 'Entrar'
  setStatus('auth-status')
}

async function showAccount(person) {
  account = person
  $('auth-panel').hidden = true
  $('loading').hidden = false
  $('profile-name').textContent = person.name
  $('profile-email').textContent = person.email
  const admin = person.role === 'admin'
  $('profile-role').textContent = admin ? 'Administrador' : 'Aluno'
  $('profile-link').hidden = $('logout').hidden = false
  $('admin-link').hidden = $('administracao').hidden = $('notices-discovery').hidden =
    $('notice-import-direct').hidden = !admin
  $('notices-link').hidden = $('certifications-link').hidden = false
  showWorkspace()
  $('delete-account-panel').hidden = admin
  $('import-progress').hidden = !legacyProgress().length
  await init()
  if (admin && window.location.hash === '#administracao') void loadSuggestions()
}

document.querySelector('.auth-modes').addEventListener('click', event => {
  const button = event.target.closest('[data-auth-mode]')
  if (button) setAuthMode(button.dataset.authMode)
})

$('auth-form').addEventListener('submit', async event => {
  event.preventDefault()
  const submit = $('auth-submit')
  if (submit.disabled) return
  const payload = { email: $('auth-email').value.trim(), password: $('auth-password').value }
  const registering = authMode === 'register'
  if (registering) {
    if (!$('auth-accepted').checked || !legalVersion) {
      setStatus('auth-status', 'Confirme os termos de uso e a leitura do aviso de privacidade.', true)
      return
    }
    payload.name = $('auth-name').value.trim()
    payload.accepted_version = legalVersion
  }
  submit.disabled = true
  setStatus('auth-status', registering ? 'Criando conta…' : 'Verificando acesso…')
  try {
    const { account: person } = await api('/auth/' + authMode, payload)
    $('auth-password').value = ''
    await showAccount(person)
  } catch (error) {
    setStatus('auth-status', error.message, true)
  } finally {
    submit.disabled = false
  }
})

function pausePendingWork() {
  audioRequest?.abort()
  reinforcement?.abort()
  audio.pause()
}

$('logout').addEventListener('click', async () => {
  $('logout').disabled = true
  try {
    await api('/auth/logout', {})
    pausePendingWork()
    window.location.assign('/')
  } catch (error) {
    $('logout').disabled = false
    setStatus('profile-status', error.message, true)
    $('perfil').scrollIntoView({ block: 'start' })
  }
})


function renderQuestionPreferences(prefs) {
  $('question-use-gemini').checked = prefs.use_gemini
  $('question-gemini-key').value = ''
  $('question-remove-key').hidden = !prefs.has_gemini_key
  $('question-key-state').textContent = prefs.has_gemini_key
    ? 'Chave protegida no servidor. Preencha apenas para substituí-la.'
    : 'Sem chave cadastrada. O treino usa o Ollama por padrão.'
}

$('question-preferences').addEventListener('toggle', async () => {
  if (!$('question-preferences').open || !account) return
  const form = $('question-preferences-form')
  const submit = form.querySelector('button[type=submit]')
  submit.disabled = true
  try {
    renderQuestionPreferences(await api('/auth/question-preferences'))
    setStatus('question-preferences-status')
  } catch (error) {
    setStatus('question-preferences-status', error.message, true)
  } finally { submit.disabled = false }
})

async function saveQuestionPreferences(remove = false) {
  const form = $('question-preferences-form')
  const submit = form.querySelector('button[type=submit]')
  const removeButton = $('question-remove-key')
  submit.disabled = removeButton.disabled = true
  try {
    const key = $('question-gemini-key').value.trim()
    const payload = {
      use_gemini: !remove && $('question-use-gemini').checked,
      remove_gemini_key: remove,
    }
    if (!remove && key) payload.gemini_api_key = key
    const prefs = await api('/auth/question-preferences', payload)
    renderQuestionPreferences(prefs)
    setStatus('question-preferences-status', prefs.use_gemini && prefs.has_gemini_key
      ? 'Gemini configurado como alternativa ao Ollama.'
      : 'Preferência salva. O Ollama segue como gerador padrão.')
  } catch (error) { setStatus('question-preferences-status', error.message, true) }
  finally { submit.disabled = removeButton.disabled = false }
}

$('question-preferences-form').addEventListener('submit', event => {
  event.preventDefault()
  void saveQuestionPreferences()
})
$('question-remove-key').addEventListener('click', () => void saveQuestionPreferences(true))

$('import-progress').addEventListener('click', () => {
  try {
    let moved = 0
    for (const key of legacyProgress()) {
      const target = 'concurseiro-conta-' + account.id + ':' + key
      if (localStorage.getItem(target) !== null) continue
      localStorage.setItem(target, localStorage.getItem(key))
      localStorage.removeItem(key)
      moved += 1
    }
    if (moved) {
      const lessonId = storage.get('trajeto-aula')
      if (lessonId) showLesson(lessonId)
    }
    $('import-progress').hidden = true
    setStatus('profile-status', moved ? 'Progresso importado.' : 'Os dados atuais da sua conta foram preservados.')
  } catch {
    setStatus('profile-status', 'O navegador não disponibilizou o progresso anterior.', true)
  }
})

$('export-account').addEventListener('click', async () => {
  const button = $('export-account')
  button.disabled = true
  try {
    const details = await api('/auth/export')
    const file = new Blob([JSON.stringify({ ...details, progresso_neste_navegador: localProgress() }, null, 2)], { type: 'application/json' })
    const href = URL.createObjectURL(file)
    const link = document.createElement('a')
    link.href = href
    link.download = 'meus-dados-concurseiro.json'
    link.click()
    setTimeout(() => URL.revokeObjectURL(href), 1000)
    setStatus('profile-status', 'Dados preparados para download.')
  } catch (error) { setStatus('profile-status', error.message, true) }
  finally { button.disabled = false }
})

$('delete-account-form').addEventListener('submit', async event => {
  event.preventDefault()
  if (!window.confirm('Excluir a conta e o progresso deste navegador? Esta ação é permanente.')) return
  const button = $('delete-account-button')
  button.disabled = true
  try {
    await api('/auth/delete', { password: $('delete-password').value })
    pausePendingWork()
    const prefix = 'concurseiro-conta-' + account.id + ':'
    try { for (const key of storageKeys()) if (key.startsWith(prefix)) localStorage.removeItem(key) } catch { /* armazenamento indisponível */ }
    window.location.assign('/')
  } catch (error) {
    $('delete-password').value = ''
    button.disabled = false
    setStatus('profile-status', error.message, true)
  }
})

async function loadSuggestions() {
  if (account?.role !== 'admin') return
  const refresh = $('admin-refresh')
  refresh.disabled = true
  setStatus('admin-status', 'Carregando sugestões…')
  try {
    const { suggestions } = await api('/admin/sugestoes')
    const dates = new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeStyle: 'short' })
    $('admin-suggestions').innerHTML = suggestions.map(item =>
      '<article class="question"><p class="meta">' + esc(dates.format(new Date(item.created_at))) +
      '</p><p class="admin-message">' + esc(item.message) +
      '</p><button type="button" data-delete-suggestion="' + item.id + '">Excluir sugestão</button></article>'
    ).join('')
    setStatus('admin-status', suggestions.length ? '' : 'Ainda não há sugestões.')
  } catch (error) { setStatus('admin-status', error.message, true) }
  finally { refresh.disabled = false }
}

$('admin-link').addEventListener('click', () => void loadSuggestions())
$('admin-refresh').addEventListener('click', () => void loadSuggestions())
$('admin-suggestions').addEventListener('click', async event => {
  const button = event.target.closest('[data-delete-suggestion]')
  if (!button || !window.confirm('Excluir esta sugestão?')) return
  button.disabled = true
  try {
    await api('/admin/sugestoes/' + button.dataset.deleteSuggestion + '/excluir', {})
    await loadSuggestions()
  } catch (error) {
    button.disabled = false
    setStatus('admin-status', error.message, true)
  }
})

const noticeDates = new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeStyle: 'short' })
let noticesTimer, selectedNotice, renderedNotices
const availableNotices = new Map()

function showWorkspace(focus = false) {
  if (!account) return
  const noticesPage = $('editais')
  const certPage = $('certificacoes')
  const certMatch = /^#certificacoes(?:\/([a-z0-9-]+))?$/.exec(window.location.hash)
  const wasShowingCertificates = !certPage.hidden
  certPage.hidden = !certMatch
  if (certMatch) {
    $('certifications-link').setAttribute('aria-current', 'page')
    void showCertifications(certMatch[1], focus)
  } else {
    $('certifications-link').removeAttribute('aria-current')
  }
  const studyMatch = /^#estudo-edital\/([a-z0-9-]+)$/.exec(window.location.hash)
  const showingNotices = Boolean(studyMatch) || ['#editais', '#notices-discovery'].includes(window.location.hash)
  const wasShowingNotices = !noticesPage.hidden
  const enteringNotices = showingNotices && !wasShowingNotices
  noticesPage.hidden = !showingNotices
  const leavingStudy = showingNotices || Boolean(certMatch)
  $('estudo').hidden = leavingStudy
  $('suggestion-link').hidden = leavingStudy || !contest
  $('official').hidden = leavingStudy || !contest
  if (showingNotices) {
    $('notices-link').setAttribute('aria-current', 'page')
    const wasStudying = Boolean(currentStudy)
    const changingStudy = studyMatch && studyMatch[1] !== currentStudy
    showImportedStudy(studyMatch?.[1])
    if (focus && changingStudy) $('study-title').focus()
    if (!studyMatch && (enteringNotices || wasStudying)) {
      void loadImportedNotices()
      if (account.role === 'admin') void loadNotices()
    }
    if (focus && enteringNotices && !studyMatch) $('notices-heading').focus()
  } else {
    showImportedStudy()
    $('notices-link').removeAttribute('aria-current')
    clearTimeout(noticesTimer)
    if (focus && !certMatch && (wasShowingNotices || wasShowingCertificates)) {
      const destination = ['#perfil', '#administracao', '#sugestao'].includes(window.location.hash) ?
        window.location.hash.slice(1) : 'estudo'
      $(destination).scrollIntoView()
    }
  }
}
window.addEventListener('hashchange', () => showWorkspace(true))

async function loadNotices() {
  clearTimeout(noticesTimer)
  if (account?.role !== 'admin' || $('editais').hidden || currentStudy) return
  try {
    const { sources, running, attempted_at } = await api('/editais')
    if ($('editais').hidden || currentStudy) return
    $('notices-search').disabled = running
    $('notices-sources').innerHTML = sources.map(source => {
      const state = source.error ? 'Consulta indisponível nesta atualização' :
        'Consultada em ' + noticeDates.format(new Date(source.checked_at))
      return '<li>' + url(source.url, source.label) + ' · ' + esc(state) + '</li>'
    }).join('')
    availableNotices.clear()
    const rows = sources.flatMap(source => source.results.map(item => {
      availableNotices.set(item.code, item)
      return '<li class="notice-row"><div><h3>' + url(item.url, item.title) + '</h3><p>' + esc(item.source) +
        '</p></div><button type="button" data-notice="' + esc(item.code) + '">' +
        (item.has_official_pdf ? 'Publicar PDF oficial' : 'Selecionar PDF') +
        '</button><p class="notice-card-status" role="status" hidden></p></li>'
    })).join('')
    if (rows !== renderedNotices) {
      $('notices-results').innerHTML = rows
      renderedNotices = rows
    }
    setStatus('notices-state', running ? 'Buscando publicações nas fontes…' : attempted_at ?
      (availableNotices.size ? 'Última busca em ' : 'Nenhum concurso com inscrições abertas confirmadas. Última busca em ') +
        noticeDates.format(new Date(attempted_at)) : 'Aguardando a primeira busca.')
    noticesTimer = setTimeout(loadNotices, running || !attempted_at ? 2000 : 60000)
  } catch (error) {
    setStatus('notices-state', error.message, true)
    $('notices-search').disabled = false
  }
}

function contestDocuments(group) {
  const rows = group.documents.map(document => {
    const href = '/api/editais/importados/' + encodeURIComponent(document.id)
    const edition = document.edition ? ' · nº ' + esc(document.edition) : ''
    const studyLink = document.study ?
      '<a href="#estudo-edital/' + encodeURIComponent(document.id) + '">Estudar por cargo</a>' : ''
    return '<li class="notice-row"><div><strong>' + esc(document.label) + edition + '</strong><p>' +
      document.pages + ' pág.</p></div><div class="study-doc-links"><a class="notice-download" href="' + href +
      '" aria-label="' + esc('Baixar ' + document.label + ' de ' + group.title) + '">Baixar PDF</a>' + studyLink + '</div></li>'
  }).join('')
  const list = '<ul class="notices-list contest-documents">' + rows + '</ul>'
  return group.documents.length === 1 ? list :
    '<details><summary>' + group.documents.length + ' documentos</summary>' + list + '</details>'
}

async function loadImportedNotices() {
  if (!account) return
  try {
    const { contests } = await api('/concursos/disponiveis')
    $('notices-imported').innerHTML = '<li class="competition-card"><h3>INB · Edital 01/2026</h3>' +
      '<p>Administrador</p><a href="#estudo">Abrir estudo e simulado</a></li>' +
      contests.map(group => '<li class="competition-card"><h3>' + esc(group.title) + '</h3>' +
        (group.materials_url ? '<p>' + url(group.materials_url, 'Material oficial da prova prática') + '</p>' : '') +
        contestDocuments(group) + '</li>').join('')
    setStatus('notices-library-status')
  } catch (error) { setStatus('notices-library-status', error.message, true) }
}

$('notices-search').addEventListener('click', async () => {
  $('notices-search').disabled = true
  try {
    await api('/admin/editais/buscar', {})
    await loadNotices()
  } catch (error) {
    $('notices-search').disabled = false
    setStatus('notices-state', error.message, true)
  }
})
const noticeDialog = $('notice-dialog')
const noticeForm = $('notice-upload')
const noticeSubmit = noticeForm.querySelector('button[type=submit]')
const noticeCancel = $('notice-cancel')

function openNoticeImport(item) {
  if (account?.role !== 'admin' || noticeDialog.open) return
  selectedNotice = item
  noticeForm.reset()
  noticeForm.hidden = false
  $('notice-publication').hidden = true
  $('notice-source-row').hidden = !item
  if (item) $('notice-official-source').href = item.url
  $('notice-title').value = item?.title || ''
  setStatus('notice-upload-status', '')
  noticeDialog.showModal()
  $(item ? 'notice-file' : 'notice-title').focus()
}

$('notice-import-direct').addEventListener('click', () => openNoticeImport())
$('notices-results').addEventListener('click', async event => {
  const button = event.target.closest('[data-notice]')
  const item = button && availableNotices.get(button.dataset.notice)
  if (!item || account?.role !== 'admin') return
  if (!item.has_official_pdf) {
    openNoticeImport(item)
    return
  }
  const status = button.parentElement.querySelector('.notice-card-status')
  status.hidden = false
  status.textContent = 'Baixando e publicando o PDF oficial…'
  button.disabled = true
  try {
    const { already_imported } = await api('/admin/editais/' + encodeURIComponent(item.code) + '/importar-pdf', {})
    status.textContent = already_imported ? 'Este PDF já está disponível aos alunos.' : 'Edital publicado para os alunos.'
    await loadImportedNotices()
  } catch (error) {
    status.textContent = error.message
    openNoticeImport(item)
    setStatus('notice-upload-status', error.message, true)
  } finally { button.disabled = false }
})
noticeCancel.addEventListener('click', () => noticeDialog.close())
$('notice-confirm').addEventListener('click', () => noticeDialog.close())
noticeDialog.addEventListener('cancel', event => {
  if (noticeSubmit.disabled) event.preventDefault()
})
noticeForm.addEventListener('submit', async event => {
  event.preventDefault()
  const file = $('notice-file').files[0]
  if (!file) return
  if (file.size > 25 * 1024 * 1024) {
    setStatus('notice-upload-status', 'O PDF pode ter até 25 MB.', true)
    return
  }
  noticeSubmit.disabled = noticeCancel.disabled = true
  setStatus('notice-upload-status', 'Publicando edital…')
  try {
    const params = new URLSearchParams({ title: $('notice-title').value })
    if (selectedNotice) params.set('code', selectedNotice.code)
    const response = await fetch('/api/admin/editais/importar?' + params, {
      method: 'POST', headers: { 'Content-Type': 'application/pdf' }, body: file,
    })
    const data = await response.json()
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Não foi possível importar o PDF.')
    $('notice-source-row').hidden = true
    noticeForm.hidden = true
    $('notice-publication').hidden = false
    setStatus('notice-publication-status', data.already_imported ?
      'Este PDF já está disponível aos alunos.' : 'Edital publicado. Os alunos já podem baixar o PDF na aba Editais.')
    $('notice-confirm').focus()
    void loadImportedNotices()
  } catch (error) { setStatus('notice-upload-status', error.message, true) }
  finally { noticeSubmit.disabled = noticeCancel.disabled = false }
})

let currentStudy, studyState, studyRole, studyTimer, studyAudioJob
let studyAnswers = {}, studyItems = [], studyIndex = 0
const studyLetters = 'ABCDE'
const dailyDocument = 'banco-do-estado-do-espirito-santo-banestes-banescor-6dd9fa95c9ebcd2d'
let dailyData, dailyTimer, dailyAnswers = {}, dailyIndex = 0, dailyLoad = 0

function showImportedStudy(identifier) {
  $('notices-layout').hidden = Boolean(identifier)
  $('study-edital').hidden = !identifier
  $('notice-import-direct').hidden = Boolean(identifier) || account?.role !== 'admin'
  if (identifier === currentStudy) return
  clearTimeout(studyTimer)
  studyAudioJob?.abort()
  $('study-audio').pause()
  $('study-audio').hidden = true
  currentStudy = identifier
  clearTimeout(dailyTimer)
  dailyLoad++
  dailyData = undefined
  $('daily-panel').open = false
  $('daily-panel').hidden = identifier !== dailyDocument
  $('daily-date').value = ''
  studyState = studyRole = undefined
  $('study-content').hidden = $('study-role-controls').hidden = $('study-retry').hidden = true
  $('study-lessons').innerHTML = ''
  if (!identifier) return
  clearTimeout(noticesTimer)
  $('study-source').href = '/api/editais/importados/' + encodeURIComponent(identifier)
  setStatus('study-audio-status')
  renderStudyProgress({ state: 'loading' })
  void loadStudyState(identifier)
}


function dailyKey(day, bank) {
  return 'banestes-questoes-diarias:' + (bank === 'personal' ? 'personal:' : '') + day
}

function formatStudyDate(day) {
  return day.split('-').reverse().join('/')
}

function renderDaily() {
  const { questions, total, state, groups, date, today, message } = dailyData
  const item = questions[dailyIndex]
  const answered = questions.filter((_, index) => Number.isInteger(dailyAnswers[index])).length
  const correct = questions.filter((item, index) => dailyAnswers[index] === item.answer).length
  const available = date <= today && Boolean(total)
  const status = !total ? 'Dia de prova · consulte as orientações do cronograma.' :
    !available ? 'As questões serão preparadas na data do cronograma.' :
    (message || (state === 'ready' ? 'Treino pronto.' : 'Preparando o treino automaticamente.')) +
      ' ' + questions.length + ' de ' + total + ' questões prontas · ' + answered + ' respondidas · ' + correct + ' acertos.'
  const provider = dailyData.provider === 'gemini' ? ' O Gemini complementou a geração.' : ''
  setStatus('daily-status', status + provider)
  $('daily-retry').hidden = !available || state === 'ready' || state === 'running' ||
    (dailyData.bank !== 'personal' && account?.role !== 'admin')
  $('daily-controls').hidden = !item
  $('daily-previous').disabled = dailyIndex <= 0
  $('daily-next').disabled = dailyIndex >= questions.length - 1
  if (!item) {
    $('daily-question').innerHTML = ''
    return
  }
  let offset = 0
  const group = groups.find(group => dailyIndex < (offset += group.count))
  const chosen = dailyAnswers[dailyIndex]
  const done = Number.isInteger(chosen)
  $('daily-question').innerHTML = '<article class="question"><p class="meta">Questão ' + (dailyIndex + 1) +
    ' de ' + total + ' · ' + esc(group.title) + '</p><p class="study-question-prompt">' + esc(item.prompt) +
    '</p><div class="options">' + item.options.map((choice, index) => {
      const style = !done ? '' : index === item.answer ? ' is-correct' : index === chosen ? ' is-incorrect' : ''
      return '<button type="button" class="option' + style + '" data-daily-option="' + index + '"' +
        (done ? ' disabled' : '') + '>' + studyLetters[index] + '. ' + esc(choice) + '</button>'
    }).join('') + '</div>' + (done ? '<p class="feedback">' +
      (chosen === item.answer ? 'Correto. ' : 'Resposta certa: ' + studyLetters[item.answer] + '. ') +
      esc(item.explanation) + '</p>' : '') + '</article>'
}

async function loadDaily(day) {
  clearTimeout(dailyTimer)
  const request = ++dailyLoad
  try {
    const result = await api('/questoes-diarias' + (day ? '?day=' + encodeURIComponent(day) : ''))
    if (request !== dailyLoad || currentStudy !== dailyDocument || !$('daily-panel').open) return
    const select = $('daily-date')
    if (!select.options.length) {
      select.innerHTML = result.dates.map(date =>
        '<option value="' + esc(date) + '">' + esc(formatStudyDate(date)) + '</option>').join('')
    }
    select.disabled = false
    select.value = result.date
    if (dailyData?.date !== result.date || dailyData?.bank !== result.bank) {
      dailyIndex = 0
      try { dailyAnswers = JSON.parse(storage.get(dailyKey(result.date, result.bank)) || '{}') || {} }
      catch { dailyAnswers = {} }
      $('daily-topics').innerHTML = '<p><strong>Específicos</strong> ' + esc(result.specific) +
        '</p><p><strong>Gerais e prática</strong> ' + esc(result.general) + '</p>'
    }
    const previous = dailyData
    dailyData = result
    if (!previous || previous.date !== result.date || previous.bank !== result.bank || previous.state !== result.state ||
        previous.message !== result.message || previous.provider !== result.provider || previous.questions.length !== result.questions.length) renderDaily()
    if (result.state !== 'ready' && result.date <= result.today) {
      dailyTimer = setTimeout(() => void loadDaily(result.date), 5000)
    }
  } catch (error) {
    if (request !== dailyLoad) return
    setStatus('daily-status', error.message, true)
    if (isConnectionError(error)) dailyTimer = setTimeout(() => void loadDaily(day), 5000)
  }
}

$('daily-panel').addEventListener('toggle', () => {
  if ($('daily-panel').open && currentStudy === dailyDocument) {
    if (!dailyData) setStatus('daily-status', 'Carregando o cronograma…')
    void loadDaily($('daily-date').value)
  } else {
    dailyLoad++
    clearTimeout(dailyTimer)
  }
})
$('daily-date').addEventListener('change', () => {
  $('daily-question').innerHTML = ''
  $('daily-controls').hidden = true
  $('daily-retry').hidden = true
  dailyData = undefined
  setStatus('daily-status', 'Carregando o dia selecionado…')
  void loadDaily($('daily-date').value)
})
$('daily-retry').addEventListener('click', async () => {
  const day = dailyData?.date
  if (!day) return
  $('daily-retry').disabled = true
  try {
    await api('/questoes-diarias/' + encodeURIComponent(day) + '/priorizar', {})
    await loadDaily(day)
  } catch (error) { setStatus('daily-status', error.message, true) }
  finally { $('daily-retry').disabled = false }
})
$('daily-question').addEventListener('click', event => {
  const option = event.target.closest('[data-daily-option]')
  if (!option || !dailyData?.questions[dailyIndex] || Number.isInteger(dailyAnswers[dailyIndex])) return
  dailyAnswers[dailyIndex] = Number(option.dataset.dailyOption)
  storage.set(dailyKey(dailyData.date, dailyData.bank), JSON.stringify(dailyAnswers))
  renderDaily()
})
$('daily-previous').addEventListener('click', () => { dailyIndex--; renderDaily() })
$('daily-next').addEventListener('click', () => { dailyIndex++; renderDaily() })

function renderStudyProgress(data) {
  const working = data.state === 'running'
  const total = Number(data.total) || 0
  const done = Number(data.done) || 0
  const summary = {
    loading: 'Verificando a preparação do material…',
    queued: 'Na fila de preparação',
    running: total ? 'Gerando material · ' + done + ' de ' + total + ' aulas prontas' : 'Identificando os cargos e as disciplinas…',
    waiting: 'Geração em espera · ' + (data.message || 'Aguardando o Ollama.'),
    blocked: 'Geração pausada · ' + (data.message || 'Confira o acesso ao Ollama.'),
    failed: data.message || 'A geração foi interrompida.',
    review: data.message,
    skipped: 'Este documento é uma retificação.',
    ready: total ? 'Material pronto · ' + done + ' de ' + total + ' aulas' : 'Material gerado por IA para estudo.',
  }
  setStatus('study-state', summary[data.state] || 'Preparando material…', ['blocked', 'failed'].includes(data.state))
  const bar = $('study-progress-bar')
  bar.hidden = !total && !working
  if (total) {
    bar.max = total
    bar.value = done
  } else {
    bar.removeAttribute('value')
  }
  const step = data.progress
  let activity = ''
  if (working && step?.lesson) {
    const details = {
      writing: 'Escrevendo a aula',
      short_questions: 'Gerando uma questão por vez após demora do Ollama · ' + step.questions_done + ' de ' + step.questions_total + ' prontas',
      questions: 'Gerando questões · ' + step.questions_done + ' de ' + step.questions_total + ' prontas',
      saving: 'Salvando a aula',
    }
    if (details[step.stage]) activity = step.lesson + ' — ' + details[step.stage]
    const elapsed = Math.floor((Date.now() - Date.parse(step.updated_at)) / 1000)
    if (activity && elapsed >= 15) {
      activity += ' · Nesta etapa há ' + (elapsed < 60 ? elapsed + ' s' : Math.floor(elapsed / 60) + ' min')
    }
  }
  setStatus('study-activity', activity)
}

async function loadStudyState(identifier) {
  try {
    const data = await api('/estudos/' + encodeURIComponent(identifier))
    if (identifier !== currentStudy) return
    const changed = !studyState || studyState.done !== data.done || studyState.total !== data.total ||
      studyState.state !== data.state || studyState.progress?.updated_at !== data.progress?.updated_at
    studyState = data
    renderStudyProgress(data)
    $('study-retry').hidden = account?.role !== 'admin' || !['waiting', 'blocked', 'failed', 'review'].includes(data.state)
    $('study-role-controls').hidden = !data.roles.length
    if (data.roles.length && !studyRole) {
      $('study-cargo').innerHTML = data.roles.map(role =>
        '<option value="' + esc(role.id) + '">' + esc(role.title) + '</option>').join('')
      const selected = storage.get('edital-cargo:' + identifier)
      $('study-cargo').value = data.roles.some(role => role.id === selected) ? selected : data.roles[0].id
    }
    if (data.roles.length && (changed || !studyRole)) await loadStudyRole()
    if (currentStudy === identifier && ['queued', 'running', 'waiting', 'blocked'].includes(data.state)) {
      studyTimer = setTimeout(() => void loadStudyState(identifier), 5000)
    }
  } catch (error) {
    if (identifier === currentStudy) {
      setStatus('study-activity')
      if (isConnectionError(error)) {
        setStatus('study-state', 'Conexão interrompida. Reconectando automaticamente…')
        studyTimer = setTimeout(() => void loadStudyState(identifier), 5000)
      } else setStatus('study-state', error.message, true)
    }
  }
}

function studyProgressKey() {
  return 'edital-respostas:' + currentStudy + ':' + studyRole.id
}

async function loadStudyRole() {
  const identifier = currentStudy
  const roleId = $('study-cargo').value
  if (!identifier || !roleId) return
  try {
    const role = await api('/estudos/' + encodeURIComponent(identifier) + '/cargos/' + encodeURIComponent(roleId))
    if (identifier !== currentStudy || roleId !== $('study-cargo').value) return
    if (studyRole?.id !== role.id) {
      studyIndex = 0
      studyRole = role
      storage.set('edital-cargo:' + identifier, roleId)
      try { studyAnswers = JSON.parse(storage.get(studyProgressKey()) || '{}') || {} }
      catch { studyAnswers = {} }
      $('study-voice').innerHTML = studyState.voices.map(voice => '<option value="' + esc(voice.id) + '">' +
        esc(voice.name) + '</option>').join('')
      $('study-player').hidden = !studyState.voices.length
    } else studyRole = role

    $('study-content').hidden = false
    const openParts = new Set(Array.from($('study-lessons').querySelectorAll('details[open]'), item => item.dataset.lesson))
    studyItems = []
    $('study-lessons').innerHTML = role.sections.map(section =>
      '<section><h3>' + esc(section.name) + '</h3>' + section.parts.map(part => {
        if (!part.material) return '<p>' + esc(part.title) + ' · em preparação</p>'
        part.material.questions.forEach((question, index) =>
          studyItems.push({ key: part.id + ':' + index, question, bucket: section.bucket }))
        return '<details class="source" data-lesson="' + esc(part.id) + '"' + (openParts.has(part.id) ? ' open' : '') +
          '><summary>' + esc(part.title) + (part.material.partial ? ' · material parcial' : '') + '</summary>' +
          (part.material.partial ? '<p class="meta">' + part.material.questions.length + ' de ' + part.count +
            ' questões prontas nesta aula.</p>' : '') +
          '<p><a href="/api/editais/importados/' + encodeURIComponent(identifier) + '?visualizar=true#page=' + part.page +
          '" target="_blank" rel="noopener">Referência no edital · p. ' + part.page + '</a></p>' +
          part.material.paragraphs.map(paragraph => '<p>' + esc(paragraph) + '</p>').join('') +
          '<p><strong>Para revisar</strong> ' + esc(part.material.recap) + '</p>' +
          (studyState.voices.length ? '<button type="button" data-study-audio="' + esc(part.id) +
            '">Ouvir aula</button>' : '') + '</details>'
      }).join('') + '</section>').join('')
    studyIndex = Math.max(0, Math.min(studyIndex, studyItems.length - 1))
    renderImportedQuiz()
  } catch (error) {
    if (identifier === currentStudy) setStatus('study-state', error.message, true)
  }
}

function renderImportedQuiz() {
  const questions = $('study-question')
  const item = studyItems[studyIndex]
  const totals = {}
  for (const section of studyRole.sections) {
    const bucket = totals[section.bucket] ||= { count: 0, correct: 0, weight: section.weight }
    bucket.count += section.count
  }
  let answered = 0
  let correct = 0
  for (const row of studyItems) {
    const response = studyAnswers[row.key]
    if (!Number.isInteger(response)) continue
    answered++
    if (response === row.question.answer) {
      correct++
      totals[row.bucket].correct++
    }
  }
  const groups = Object.values(totals)
  const total = groups.reduce((count, group) => count + group.count, 0)
  const weight = groups.reduce((sum, group) => sum + group.weight, 0)
  const score = groups.reduce((sum, group) => sum + (group.correct / group.count) * group.weight, 0) / weight * 10
  $('study-score').textContent = (studyState.exam ? 'Simulado conforme o quadro do edital' : 'Treino por disciplina') +
    ' · ' + answered + ' de ' + total + ' respondidas · ' + correct + ' acertos · ' +
    (answered === total ? 'Nota final ' : 'Nota parcial ') + scoreFormatter.format(score) + ' / 10'
  $('study-quiz-controls').hidden = !item
  $('study-reset').hidden = !answered
  if (!item) {
    questions.textContent = 'As questões aparecem conforme a geração avança.'
    return
  }
  const question = item.question
  const selected = studyAnswers[item.key]
  const isAnswered = Number.isInteger(selected)
  questions.innerHTML = '<article class="question"><p><strong>Questão ' + (studyIndex + 1) + ' de ' + studyItems.length +
    ' disponíveis</strong></p><p class="study-question-prompt">' + esc(question.prompt) + '</p><div class="options">' +
    question.options.map((option, index) => '<button type="button" class="option' +
      (isAnswered && index === question.answer ? ' is-correct' : '') +
      (isAnswered && index === selected && selected !== question.answer ? ' is-incorrect' : '') +
      '" aria-pressed="' + (selected === index) + '" data-study-option="' + index + '"' +
      (isAnswered ? ' disabled' : '') + '>' + studyLetters[index] + '. ' + esc(option) + '</button>').join('') +
    '</div>' + (isAnswered ? '<p class="feedback">' + esc(question.explanation) + '</p>' : '') + '</article>'
  $('study-prev').disabled = studyIndex === 0
  $('study-next').disabled = studyIndex >= studyItems.length - 1
}

$('study-cargo').addEventListener('change', () => {
  studyAudioJob?.abort()
  $('study-audio').pause()
  $('study-audio').hidden = true
  setStatus('study-audio-status')
  void loadStudyRole()
})
$('study-prev').addEventListener('click', () => { studyIndex--; renderImportedQuiz() })
$('study-next').addEventListener('click', () => { studyIndex++; renderImportedQuiz() })
$('study-reset').addEventListener('click', () => {
  if (!studyRole || !window.confirm('Recomeçar o simulado deste cargo?')) return
  studyAnswers = {}
  studyIndex = 0
  storage.set(studyProgressKey(), '{}')
  renderImportedQuiz()
})
$('study-question').addEventListener('click', event => {
  const option = event.target.closest('[data-study-option]')
  const item = studyItems[studyIndex]
  if (!option || !item || Number.isInteger(studyAnswers[item.key])) return
  studyAnswers[item.key] = Number(option.dataset.studyOption)
  storage.set(studyProgressKey(), JSON.stringify(studyAnswers))
  renderImportedQuiz()
})
$('study-retry').addEventListener('click', async () => {
  const identifier = currentStudy
  try {
    await api('/admin/estudos/' + encodeURIComponent(identifier) + '/gerar', {})
    clearTimeout(studyTimer)
    setStatus('study-state', 'Material recolocado na fila…')
    studyTimer = setTimeout(() => void loadStudyState(identifier), 1000)
  } catch (error) { setStatus('study-state', error.message, true) }
})
$('study-lessons').addEventListener('click', async event => {
  const button = event.target.closest('[data-study-audio]')
  if (!button || !currentStudy || !studyRole) return
  studyAudioJob?.abort()
  const controller = new AbortController()
  studyAudioJob = controller
  const player = $('study-audio')
  player.pause()
  player.hidden = true
  setStatus('study-audio-status', 'Preparando áudio…')
  $('study-player').scrollIntoView({ block: 'nearest' })
  try {
    const path = '/estudos/' + encodeURIComponent(currentStudy) + '/cargos/' + encodeURIComponent(studyRole.id) +
      '/aulas/' + encodeURIComponent(button.dataset.studyAudio) + '/audio'
    let job = await api(path, { voice: $('study-voice').value }, controller.signal)
    while (job.state !== 'ready' && job.state !== 'failed' && !controller.signal.aborted) {
      await new Promise(resolve => setTimeout(resolve, 1000))
      if (controller.signal.aborted) return
      job = await api('/audio/' + job.key, undefined, controller.signal)
    }
    if (controller.signal.aborted) return
    if (job.state !== 'ready') throw new Error(job.error || 'Não foi possível gerar o áudio.')
    player.src = '/api/audio/' + job.key + '/arquivo'
    player.hidden = false
    setStatus('study-audio-status', 'Áudio pronto.')
    void player.play().catch(() => {})
  } catch (error) {
    if (!controller.signal.aborted) setStatus('study-audio-status', error.message, true)
  }
})

let certificationCatalog, certificationRequest, certificationTrack
let certificationIndex = 0, certificationAnswers = {}
const certificationKey = () => 'certificacao:' + certificationTrack.id + ':respostas-v1'

async function showCertifications(identifier, focus) {
  const route = window.location.hash
  try {
    if (!certificationCatalog) {
      setStatus('certification-status', 'Carregando certificações…')
      certificationRequest ||= api('/certificacoes')
      certificationCatalog = await certificationRequest
    }
    if (window.location.hash !== route) return
    const list = $('certification-list')
    const detail = $('certification-detail')
    const track = certificationCatalog.find(item => item.id === identifier)
    list.hidden = Boolean(track)
    detail.hidden = !track
    setStatus('certification-status', identifier && !track ? 'Trilha não encontrada.' : '')
    if (!track) {
      const cards = tracks => tracks.map(item => '<article class="certification-card"><h2><a href="#certificacoes/' +
        esc(item.id) + '">' + esc(item.title) + '</a></h2><p>' + esc(item.issuer) + '</p></article>').join('')
      $('certification-active').innerHTML = cards(certificationCatalog.filter(item => !item.notice))
      $('certification-legacy').innerHTML = cards(certificationCatalog.filter(item => item.notice))
      certificationTrack = undefined
      if (focus) $('certifications-heading').focus()
      return
    }
    if (certificationTrack?.id === track.id) return
    certificationTrack = track
    certificationIndex = 0
    try { certificationAnswers = JSON.parse(storage.get(certificationKey()) || '{}') || {} }
    catch { certificationAnswers = {} }
    $('certification-title').textContent = track.title
    $('certification-notice').textContent = track.notice
    $('certification-notice').hidden = !track.notice
    const quiz = $('certification-quiz')
    quiz.open = false
    quiz.hidden = !track.questions.length
    if (track.questions.length) {
      $('certification-quiz-title').textContent = 'Simulado · ' + track.questions.length + ' questões comentadas'
      renderCertificationQuiz()
    }
    const practices = track.practices ?? []
    $('certification-practice').hidden = !practices.length
    $('certification-area').innerHTML = practices.map((practice, index) =>
      '<option value="' + index + '">' + esc(practice.title) + '</option>').join('')
    renderCertificationPractice()
    $('certification-material').innerHTML = track.chapters.map(chapter =>
      '<details class="source"><summary>' + esc(chapter.title) + '</summary>' +
      chapter.paragraphs.map(paragraph => '<p>' + esc(paragraph) + '</p>').join('') + '</details>').join('')
    $('certification-sources').innerHTML = track.sources.map(source =>
      '<li>' + url(source.url, source.title) + '</li>').join('')
    if (focus) $('certification-title').focus()
  } catch (error) {
    certificationRequest = undefined
    if (window.location.hash === route) setStatus('certification-status', error.message, true)
  }
}

function renderCertificationPractice() {
  const area = $('certification-area')
  const exercise = certificationTrack?.practices?.[Number(area.value)]
  $('certification-exercise').innerHTML = exercise ? '<article class="question"><h4>Peça profissional</h4><p>' +
    esc(exercise.scenario) + '</p><details class="source"><summary>Ver roteiro de correção</summary><ol>' +
    exercise.checklist.map(item => '<li>' + esc(item) + '</li>').join('') + '</ol></details>' +
    '<h4>Questões discursivas</h4><ol>' + exercise.questions.map(question =>
      '<li><p>' + esc(question.prompt) + '</p><details class="source"><summary>Ver resposta comentada</summary><p>' +
      esc(question.answer) + '</p></details></li>').join('') + '</ol><p>' +
    url(exercise.source.url, exercise.source.title) + '</p></article>' : ''
}

$('certification-area').addEventListener('change', renderCertificationPractice)

function renderCertificationQuiz() {
  const questions = certificationTrack.questions
  const question = questions[certificationIndex]
  const answerFor = item => certificationAnswers[item.id]
  const answered = questions.filter(item => Number.isInteger(answerFor(item))).length
  const correct = questions.filter(item => answerFor(item) === item.answer).length
  const selected = answerFor(question)
  const done = Number.isInteger(selected)
  $('certification-score').textContent = answered + ' de ' + questions.length + ' respondidas · ' +
    correct + ' acertos · ' + (answered === questions.length ? 'Nota final ' : 'Nota parcial ') +
    scoreFormatter.format(correct * 10 / questions.length) + ' / 10'
  $('certification-question').innerHTML = '<article class="question"><p class="meta">Questão ' +
    (certificationIndex + 1) + ' de ' + questions.length + ' · ' + esc(question.topic) + '</p><p>' +
    esc(question.prompt) + '</p><div class="options">' + question.options.map((option, index) => {
      const style = !done ? '' : index === question.answer ? ' is-correct' : selected === index ? ' is-incorrect' : ''
      return '<button type="button" class="option' + style + '" aria-pressed="' + (selected === index) +
        '" data-certification-option="' + index + '"' + (done ? ' disabled' : '') + '>' +
        'ABCD'[index] + '. ' + esc(option) + '</button>'
    }).join('') + '</div>' + (done ? '<p class="feedback">' + esc(question.explanation) + '</p>' : '') + '</article>'
  $('certification-prev').disabled = certificationIndex === 0
  $('certification-next').disabled = certificationIndex === questions.length - 1
  $('certification-reset').hidden = !answered
}

$('certification-question').addEventListener('click', event => {
  const option = event.target.closest('[data-certification-option]')
  const question = certificationTrack?.questions[certificationIndex]
  if (!option || !question || Number.isInteger(certificationAnswers[question.id])) return
  certificationAnswers[question.id] = Number(option.dataset.certificationOption)
  storage.set(certificationKey(), JSON.stringify(certificationAnswers))
  renderCertificationQuiz()
})
$('certification-prev').addEventListener('click', () => { certificationIndex--; renderCertificationQuiz() })
$('certification-next').addEventListener('click', () => { certificationIndex++; renderCertificationQuiz() })
$('certification-reset').addEventListener('click', () => {
  if (!window.confirm('Recomeçar o simulado desta certificação?')) return
  certificationAnswers = {}
  certificationIndex = 0
  storage.set(certificationKey(), '{}')
  renderCertificationQuiz()
})

async function bootstrap() {
  try {
    const [legal, session] = await Promise.all([api('/legal'), api('/auth/session')])
    legalVersion = legal.version
    if (session.account) await showAccount(session.account)
    else {
      $('loading').hidden = true
      $('auth-panel').hidden = false
      $('auth-email').focus()
    }
  } catch (error) {
    if (isConnectionError(error)) {
      $('loading').textContent = 'Conexão interrompida. Reconectando automaticamente…'
      setTimeout(() => void bootstrap(), 5000)
    } else $('loading').textContent = error.message
  }
}

void bootstrap()
