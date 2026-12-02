async function legalDetails() {
  try {
    const response = await fetch('/api/legal')
    if (!response.ok) return
    const data = await response.json()
    document.getElementById('legal-version').textContent = 'Versão ' + data.version
    const operator = document.getElementById('legal-operator')
    if (operator) operator.textContent = data.operator
    const contact = document.getElementById('legal-contact')
    if (contact && data.contact) contact.textContent = 'Contato de privacidade: ' + data.contact
  } catch { /* texto de teste fica disponível sem a API */ }
}

void legalDetails()
