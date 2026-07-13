const state = {
  view: 'overview',
  status: null,
  account: null,
  report: null,
  campaigns: [],
  audiences: [],
  drafts: [],
  pendingConfirmation: null,
  pendingDelete: null,
  pendingDraftTransfer: null,
}

const $ = (selector, root = document) => root.querySelector(selector)
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)]

async function api(path, options = {}) {
  const response = await fetch(path, {
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  })
  if (response.status === 401) {
    window.location.href = '/login'
    throw new Error('Oturum gerekli')
  }
  let payload = null
  try { payload = await response.json() } catch (_) { payload = null }
  if (!response.ok) {
    const detail = payload?.detail?.message || payload?.detail || payload?.message || `HTTP ${response.status}`
    throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail))
  }
  return payload
}

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>'"]/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' })[char])
}

function showToast(message) {
  const toast = $('#toast')
  toast.textContent = message
  toast.classList.add('show')
  clearTimeout(showToast.timer)
  showToast.timer = setTimeout(() => toast.classList.remove('show'), 2800)
}

function showNotice(message) {
  const notice = $('#global-notice')
  notice.textContent = message
  notice.classList.toggle('hidden', !message)
}

function setView(view) {
  state.view = view
  $$('.nav-item').forEach((item) => item.classList.toggle('active', item.dataset.view === view))
  $$('.view').forEach((panel) => panel.classList.toggle('active', panel.dataset.viewPanel === view))
  const labels = { overview: 'Genel Bakış', campaigns: 'Kampanyalar', audiences: 'Hedef Kitleler', copy: 'Metin Masası', connection: 'Bağlantı' }
  $('#page-title').textContent = labels[view] || 'AdVardiya'
  closeMobileNav()
}

function openMobileNav() {
  $('#side-nav').classList.add('open')
  $('#mobile-scrim').classList.add('open')
}

function closeMobileNav() {
  $('#side-nav').classList.remove('open')
  $('#mobile-scrim').classList.remove('open')
}

function formatNumber(value, maximumFractionDigits = 2) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—'
  return new Intl.NumberFormat('tr-TR', { maximumFractionDigits }).format(Number(value))
}

function formatMoney(value) {
  if (value === null || value === undefined) return '—'
  const currency = state.report?.account?.currency || state.account?.currency || 'TRY'
  try { return new Intl.NumberFormat('tr-TR', { style: 'currency', currency, maximumFractionDigits: 2 }).format(Number(value)) }
  catch (_) { return `${formatNumber(value)} ${currency}` }
}

function renderChange(id, value, inverse = false) {
  const element = $(id)
  if (value === null || value === undefined) {
    element.textContent = 'Karşılaştırma yok'
    element.className = ''
    return
  }
  const numeric = Number(value)
  element.textContent = `${numeric > 0 ? '+' : ''}${formatNumber(numeric, 1)}% önceki güne göre`
  const good = inverse ? numeric < 0 : numeric > 0
  element.className = numeric === 0 ? '' : good ? 'positive' : 'negative'
}

function renderReport(report) {
  state.report = report
  const metrics = report.metrics || {}
  const comparison = report.comparison || {}
  $('#report-date').textContent = `${report.date || '—'} · ${report.comparison_date || '—'} ile karşılaştırma`
  $('#metric-spend').textContent = formatMoney(metrics.spend)
  $('#metric-roas').textContent = metrics.roas == null ? '—' : `${formatNumber(metrics.roas, 2)}x`
  $('#metric-purchases').textContent = formatNumber(metrics.purchases, 0)
  $('#metric-cpa').textContent = metrics.cpa == null ? '—' : formatMoney(metrics.cpa)
  $('#metric-ctr').textContent = `${formatNumber(metrics.ctr, 2)}%`
  $('#metric-frequency').textContent = formatNumber(metrics.frequency, 2)
  renderChange('#change-spend', comparison.spend)
  renderChange('#change-roas', comparison.roas)
  renderChange('#change-purchases', comparison.purchases)
  renderChange('#change-cpa', comparison.cpa, true)
  renderChange('#change-ctr', comparison.ctr)
  renderChange('#change-frequency', comparison.frequency, true)

  $('#account-name').textContent = report.account?.name || '—'
  $('#account-currency').textContent = report.account?.currency || '—'
  $('#account-timezone').textContent = report.account?.timezone || '—'
  const observations = report.observations || []
  $('#observation-list').innerHTML = observations.length
    ? observations.map((item) => `<div class="observation ${escapeHtml(item.severity)}"><i></i><span>${escapeHtml(item.message)}</span><code>${escapeHtml(item.code)}</code></div>`).join('')
    : '<div class="observation"><i></i><span>Otomatik gözlem bulunmadı.</span><code>stable</code></div>'
}

function renderCampaigns(campaigns, drafts = state.drafts.filter((draft) => draft.kind === 'campaign')) {
  state.campaigns = campaigns
  const body = $('#campaign-table')
  if (!campaigns.length && !drafts.length) {
    body.innerHTML = '<tr><td colspan="6" class="empty-cell">Kampanya bulunamadı.</td></tr>'
    return
  }
  const draftRows = drafts.map((draft) => {
    const campaign = draft.payload || {}
    return `<tr>
      <td><span class="campaign-name">${escapeHtml(campaign.name)}</span><br><small>Yerel · ${escapeHtml(draft.id.slice(0, 8))}</small></td>
      <td>${escapeHtml(campaign.objective || '—')}</td>
      <td><span class="status-tag ${draft.state === 'transferred' ? '' : 'draft'}">${draft.state === 'transferred' ? 'AKTARILDI' : 'TASLAK'}</span></td>
      <td>${draft.state === 'transferred' ? escapeHtml(draft.meta_result?.id || 'Meta kaydı') : "Meta'ya aktarılmadı"}</td>
      <td>${escapeHtml((draft.updated_at || '—').replace('T', ' ').slice(0, 16))}</td>
      <td><div class="row-actions"><button class="row-action" data-draft-action="edit" data-draft-id="${escapeHtml(draft.id)}">Düzenle</button>${draft.state === 'transferred' ? '' : `<button class="row-action" data-draft-action="transfer" data-draft-id="${escapeHtml(draft.id)}">Meta'ya aktar</button>`}<button class="row-action delete" data-draft-action="delete" data-draft-id="${escapeHtml(draft.id)}">Sil</button></div></td>
    </tr>`
  })
  const remoteRows = campaigns.map((campaign) => {
    const active = campaign.effective_status === 'ACTIVE' || campaign.status === 'ACTIVE'
    const nextStatus = active ? 'PAUSED' : 'ACTIVE'
    const budget = campaign.daily_budget || campaign.lifetime_budget
    return `<tr>
      <td><span class="campaign-name">${escapeHtml(campaign.name)}</span><br><small>${escapeHtml(campaign.id)}</small></td>
      <td>${escapeHtml(campaign.objective || '—')}</td>
      <td><span class="status-tag ${active ? '' : 'paused'}">${escapeHtml(campaign.effective_status || campaign.status || '—')}</span></td>
      <td>${budget ? escapeHtml(budget) : 'Hesap düzeyi'}</td>
      <td>${escapeHtml((campaign.updated_time || '—').replace('T', ' ').slice(0, 16))}</td>
      <td><div class="row-actions"><button class="row-action" data-campaign-id="${escapeHtml(campaign.id)}" data-campaign-name="${escapeHtml(campaign.name)}" data-next-status="${nextStatus}">${active ? 'Duraklat' : 'Etkinleştir'}</button></div></td>
    </tr>`
  })
  body.innerHTML = [...draftRows, ...remoteRows].join('')
}

function renderAudiences(audiences, drafts = state.drafts.filter((draft) => draft.kind === 'audience')) {
  state.audiences = audiences
  const list = $('#audience-list')
  if (!audiences.length && !drafts.length) {
    list.innerHTML = '<div class="empty-state">Kayıtlı hedef kitle bulunamadı.</div>'
    return
  }
  const draftCards = drafts.map((draft) => {
    const audience = draft.payload || {}
    const targeting = audience.targeting || {}
    const countries = targeting.geo_locations?.countries?.join(', ') || 'Konum yok'
    return `<article class="audience-item"><h3>${escapeHtml(audience.name)}</h3><p>${escapeHtml(audience.description || 'Yerel hedef kitle taslağı.')}</p><div class="audience-meta"><span>${escapeHtml(countries)} · ${escapeHtml(targeting.age_min || 18)}-${escapeHtml(targeting.age_max || 65)}</span><span>${draft.state === 'transferred' ? 'AKTARILDI' : 'TASLAK'}</span></div><div class="audience-actions"><button class="row-action" data-draft-action="edit" data-draft-id="${escapeHtml(draft.id)}">Düzenle</button>${draft.state === 'transferred' ? '' : `<button class="row-action" data-draft-action="transfer" data-draft-id="${escapeHtml(draft.id)}">Meta'ya aktar</button>`}<button class="row-action delete" data-draft-action="delete" data-draft-id="${escapeHtml(draft.id)}">Sil</button></div></article>`
  })
  const remoteCards = audiences.map((audience) => {
    const low = audience.approximate_count_lower_bound
    const high = audience.approximate_count_upper_bound
    const size = low != null && high != null ? `${formatNumber(low, 0)}–${formatNumber(high, 0)}` : 'Tahmin yok'
    return `<article class="audience-item"><h3>${escapeHtml(audience.name)}</h3><p>${escapeHtml(audience.description || 'Açıklama eklenmemiş.')}</p><div class="audience-meta"><span>${size}</span><span>${escapeHtml(audience.id)}</span></div></article>`
  })
  list.innerHTML = [...draftCards, ...remoteCards].join('')
}

async function loadConnectionStatus() {
  const [status, codex, browser] = await Promise.all([
    api('/api/meta-ads/status'),
    api('/api/meta-ads/codex/status'),
    api('/api/meta-ads/browser/status'),
  ])
  state.status = status
  const pill = $('#connection-pill')
  pill.classList.remove('connected', 'browser')
  if (status.configured) {
    pill.classList.add('connected')
    pill.querySelector('span').textContent = 'Marketing API'
    $('#api-status').textContent = 'Bağlı'
    $('#account-mode').textContent = `API ${status.graph_version}`
    showNotice('')
  } else {
    pill.classList.add('browser')
    pill.querySelector('span').textContent = browser.running ? 'Playwright açık' : 'Tarayıcı modu'
    $('#api-status').textContent = 'Yapılandırılmadı'
    $('#account-mode').textContent = 'Playwright'
    showNotice('Marketing API yapılandırılmadı. Tarayıcı modunda giriş yapabilir veya Meta erişim bilgilerini .env dosyasına ekleyebilirsiniz.')
  }
  $('#codex-mode').textContent = codex.available ? 'Yerel oturum' : 'Bulunamadı'
  $('#local-codex-status').textContent = codex.available ? 'Hazır' : 'Codex bulunamadı'
  $('#browser-status').textContent = browser.running ? (browser.logged_in_likely ? 'Açık · giriş algılandı' : 'Açık · giriş bekleniyor') : 'Kapalı'
  return { status, codex, browser }
}

async function loadApiData() {
  const draftResponse = await api('/api/meta-ads/drafts')
  state.drafts = draftResponse.data || []
  if (!state.status?.configured) {
    renderCampaigns([])
    renderAudiences([])
    $('#explain-report').disabled = true
    return
  }
  $('#explain-report').disabled = false
  const [account, report, campaigns, audiences] = await Promise.all([
    api('/api/meta-ads/account'), api('/api/meta-ads/daily-report'), api('/api/meta-ads/campaigns'), api('/api/meta-ads/audiences'),
  ])
  state.account = account
  renderReport(report)
  renderCampaigns(campaigns.data || [])
  renderAudiences(audiences.data || [])
}

async function refreshAll() {
  $('#refresh-view').disabled = true
  try {
    await loadConnectionStatus()
    await loadApiData()
  } catch (error) {
    showNotice(error.message)
  } finally {
    $('#refresh-view').disabled = false
  }
}

async function previewAction(action, payload) {
  if (!state.status?.configured) {
    setView('connection')
    showToast('API yoksa değişikliği Codex Playwright oturumunda yapın.')
    return
  }
  try {
    const preview = await api('/api/meta-ads/actions/preview', { method: 'POST', body: JSON.stringify({ action, payload }) })
    state.pendingConfirmation = preview.confirmation_token
    state.pendingDelete = null
    $('#confirm-title').textContent = 'İşlemi onaylayın'
    $('#confirm-summary').textContent = preview.summary
    $('#confirm-payload').textContent = JSON.stringify(preview.payload, null, 2)
    $('#confirm-action').textContent = 'Onayla ve uygula'
    $('#confirm-modal').classList.remove('hidden')
  } catch (error) {
    state.pendingDraftTransfer = null
    showToast(error.message)
  }
}

async function executePending() {
  if (state.pendingDelete) {
    const button = $('#confirm-action')
    button.disabled = true
    try {
      await api(`/api/meta-ads/drafts/${encodeURIComponent(state.pendingDelete)}`, { method: 'DELETE' })
      closeConfirmModal()
      closeDraftModal()
      showToast('Taslak kalıcı olarak silindi.')
      await loadApiData()
    } catch (error) { showToast(error.message) }
    finally { button.disabled = false }
    return
  }
  if (!state.pendingConfirmation) return
  const button = $('#confirm-action')
  button.disabled = true
  try {
    const transferredDraftId = state.pendingDraftTransfer
    const executed = await api('/api/meta-ads/actions/execute', { method: 'POST', body: JSON.stringify({ confirmation_token: state.pendingConfirmation }) })
    closeConfirmModal()
    showToast('İşlem uygulandı ve Meta tarafından kabul edildi.')
    if (transferredDraftId) {
      try {
        await api(`/api/meta-ads/drafts/${encodeURIComponent(transferredDraftId)}/transferred`, {
          method: 'POST',
          body: JSON.stringify({ result: executed.result || {} }),
        })
      } catch (error) {
        showNotice(`Meta işlemi tamamlandı; yerel taslak durumu güncellenemedi: ${error.message}`)
      }
    }
    await refreshAll()
  } catch (error) { showToast(error.message) }
  finally { button.disabled = false }
}

function closeConfirmModal() {
  state.pendingConfirmation = null
  state.pendingDelete = null
  state.pendingDraftTransfer = null
  $('#confirm-modal').classList.add('hidden')
}

async function openBrowser() {
  $('#open-browser').disabled = true
  try {
    const result = await api('/api/meta-ads/browser/open', { method: 'POST' })
    $('#browser-status').textContent = result.logged_in_likely ? 'Açık · giriş algılandı' : 'Açık · giriş bekleniyor'
    $('#browser-preview').classList.remove('hidden')
    showToast('Chrome açıldı. Gerekirse Meta girişini görünür pencerede tamamlayın.')
  } catch (error) { showToast(error.message) }
  finally { $('#open-browser').disabled = false }
}

async function closeBrowser() {
  try {
    await api('/api/meta-ads/browser/close', { method: 'POST' })
    $('#browser-status').textContent = 'Kapalı'
    showToast('Playwright tarayıcı oturumu kapatıldı.')
  } catch (error) { showToast(error.message) }
}

async function readBrowser() {
  try {
    const result = await api('/api/meta-ads/browser/visible')
    $('#browser-text').textContent = result.text || 'Görünür içerik bulunamadı.'
    $('#browser-preview').classList.remove('hidden')
  } catch (error) { showToast(error.message) }
}

async function generateCopy(event) {
  event.preventDefault()
  const button = $('#generate-copy')
  button.disabled = true
  button.textContent = 'Codex yazıyor…'
  try {
    const result = await api('/api/meta-ads/codex/ad-copy', {
      method: 'POST',
      body: JSON.stringify({
        product: $('#copy-product').value,
        audience: $('#copy-audience').value,
        offer: $('#copy-offer').value,
        verified_facts: $('#copy-facts').value,
        tone: $('#copy-tone').value,
      }),
    })
    $('#copy-output').textContent = result.content
    $('#copy-result-button').disabled = false
  } catch (error) {
    $('#copy-output').textContent = `Taslak üretilemedi: ${error.message}`
  } finally {
    button.disabled = false
    button.textContent = '3 taslak üret'
  }
}

async function explainReport() {
  const button = $('#explain-report')
  button.disabled = true
  button.textContent = 'Codex inceliyor…'
  try {
    const result = await api('/api/meta-ads/codex/explain-report', { method: 'POST' })
    $('#analysis-output').textContent = result.content
    $('#analysis-output-wrap').classList.remove('hidden')
  } catch (error) { showToast(error.message) }
  finally { button.disabled = false; button.textContent = 'Codex ile yorumla' }
}

function draftById(draftId) {
  return state.drafts.find((draft) => draft.id === draftId) || null
}

function openDraftModal(kind, draft = null) {
  const campaign = kind === 'campaign'
  $('#draft-kind').value = kind
  $('#draft-id').value = draft?.id || ''
  $('#campaign-draft-fields').classList.toggle('hidden', !campaign)
  $('#audience-draft-fields').classList.toggle('hidden', campaign)
  $$('input, textarea, select', $('#campaign-draft-fields')).forEach((field) => { field.disabled = !campaign })
  $$('input, textarea, select', $('#audience-draft-fields')).forEach((field) => { field.disabled = campaign })
  $('#draft-title').textContent = campaign ? 'Kampanya taslağı' : 'Hedef kitle taslağı'
  $('#draft-description').textContent = campaign
    ? 'Kampanya düzeyindeki bilgileri kaydedin; Meta aktarımı her zaman PAUSED oluşturulur.'
    : 'Hedefleme koşullarını doğrulayın ve kayıtlı kitle olarak aktarın.'
  $('#delete-draft').classList.toggle('hidden', !draft)
  if (campaign) {
    const payload = draft?.payload || {}
    $('#campaign-draft-name').value = payload.name || ''
    $('#campaign-draft-objective').value = payload.objective || 'OUTCOME_SALES'
    $('#campaign-draft-category').value = payload.special_ad_categories?.[0] || ''
    $('#campaign-draft-notes').value = payload.notes || ''
  } else {
    const payload = draft?.payload || {}
    const targeting = payload.targeting || { geo_locations: { countries: ['TR'] }, age_min: 18, age_max: 65 }
    $('#audience-draft-name').value = payload.name || ''
    $('#audience-draft-description').value = payload.description || ''
    $('#audience-draft-countries').value = targeting.geo_locations?.countries?.join(', ') || 'TR'
    $('#audience-draft-age-min').value = targeting.age_min || 18
    $('#audience-draft-age-max').value = targeting.age_max || 65
    $('#audience-draft-targeting').value = JSON.stringify(targeting, null, 2)
  }
  $('#draft-modal').classList.remove('hidden')
  setTimeout(() => $(campaign ? '#campaign-draft-name' : '#audience-draft-name').focus(), 0)
}

function closeDraftModal() {
  $('#draft-modal').classList.add('hidden')
  $('#draft-form').reset()
  $('#draft-id').value = ''
}

function collectDraftPayload(kind) {
  if (kind === 'campaign') {
    const category = $('#campaign-draft-category').value
    return {
      name: $('#campaign-draft-name').value,
      objective: $('#campaign-draft-objective').value,
      buying_type: 'AUCTION',
      special_ad_categories: category ? [category] : [],
      notes: $('#campaign-draft-notes').value,
    }
  }
  let targeting = {}
  const raw = $('#audience-draft-targeting').value.trim()
  if (raw) {
    try { targeting = JSON.parse(raw) }
    catch (_) { throw new Error('Gelişmiş targeting alanı geçerli JSON olmalı.') }
  }
  const countries = $('#audience-draft-countries').value.split(',').map((item) => item.trim().toUpperCase()).filter(Boolean)
  targeting.geo_locations = { ...(targeting.geo_locations || {}), countries }
  targeting.age_min = Number($('#audience-draft-age-min').value)
  targeting.age_max = Number($('#audience-draft-age-max').value)
  return {
    name: $('#audience-draft-name').value,
    description: $('#audience-draft-description').value,
    targeting,
  }
}

async function transferDraft(draft) {
  const action = draft.kind === 'campaign' ? 'create_campaign' : 'create_saved_audience'
  if (state.status?.configured) {
    state.pendingDraftTransfer = draft.id
    await previewAction(action, draft.payload)
    return
  }
  await openBrowser()
  showToast('Taslak kaydedildi. Ads Manager penceresinde girişten sonra taslağa devam edin.')
}

async function saveDraft(event) {
  event.preventDefault()
  const submitter = event.submitter
  const shouldTransfer = submitter?.dataset.draftSubmit === 'transfer'
  const kind = $('#draft-kind').value
  const buttons = $$('[data-draft-submit]', $('#draft-form'))
  buttons.forEach((button) => { button.disabled = true })
  try {
    const payload = collectDraftPayload(kind)
    const saved = await api(`/api/meta-ads/drafts/${kind}`, {
      method: 'POST',
      body: JSON.stringify({ draft_id: $('#draft-id').value || null, payload }),
    })
    const existing = state.drafts.findIndex((draft) => draft.id === saved.id)
    if (existing >= 0) state.drafts[existing] = saved
    else state.drafts.unshift(saved)
    closeDraftModal()
    renderCampaigns(state.campaigns)
    renderAudiences(state.audiences)
    showToast('Taslak kalıcı olarak kaydedildi.')
    if (shouldTransfer) await transferDraft(saved)
  } catch (error) { showToast(error.message) }
  finally { buttons.forEach((button) => { button.disabled = false }) }
}

function requestDeleteDraft(draftId) {
  const draft = draftById(draftId)
  if (!draft) return
  state.pendingConfirmation = null
  state.pendingDelete = draftId
  $('#confirm-title').textContent = 'Taslağı silin'
  $('#confirm-summary').textContent = `${draft.payload?.name || 'Adsız taslak'} kalıcı olarak silinecek.`
  $('#confirm-payload').textContent = JSON.stringify(draft.payload, null, 2)
  $('#confirm-action').textContent = 'Taslağı sil'
  $('#confirm-modal').classList.remove('hidden')
}

function handleDraftAction(button) {
  const draft = draftById(button.dataset.draftId)
  if (!draft) return
  if (button.dataset.draftAction === 'edit') openDraftModal(draft.kind, draft)
  if (button.dataset.draftAction === 'transfer') transferDraft(draft).catch((error) => showToast(error.message))
  if (button.dataset.draftAction === 'delete') requestDeleteDraft(draft.id)
}

function bindEvents() {
  $$('.nav-item').forEach((item) => item.addEventListener('click', () => setView(item.dataset.view)))
  $('#open-nav').addEventListener('click', openMobileNav)
  $('#close-nav').addEventListener('click', closeMobileNav)
  $('#mobile-scrim').addEventListener('click', closeMobileNav)
  $('#refresh-view').addEventListener('click', refreshAll)
  $('#explain-report').addEventListener('click', explainReport)
  $('#campaign-table').addEventListener('click', (event) => {
    const draftButton = event.target.closest('[data-draft-action]')
    if (draftButton) { handleDraftAction(draftButton); return }
    const button = event.target.closest('[data-campaign-id]')
    if (!button) return
    previewAction('set_status', { object_type: 'campaign', object_id: button.dataset.campaignId, status: button.dataset.nextStatus })
  })
  $('#confirm-action').addEventListener('click', executePending)
  $('#cancel-action').addEventListener('click', closeConfirmModal)
  $('#confirm-modal').addEventListener('click', (event) => { if (event.target.id === 'confirm-modal') closeConfirmModal() })
  $('#open-browser').addEventListener('click', openBrowser)
  $('#close-browser').addEventListener('click', closeBrowser)
  $('#read-browser').addEventListener('click', readBrowser)
  $('#audience-list').addEventListener('click', (event) => {
    const button = event.target.closest('[data-draft-action]')
    if (button) handleDraftAction(button)
  })
  $('#copy-form').addEventListener('submit', generateCopy)
  $('#copy-result-button').addEventListener('click', () => navigator.clipboard.writeText($('#copy-output').textContent).then(() => showToast('Metin panoya kopyalandı.')))
  $('#new-campaign').addEventListener('click', () => openDraftModal('campaign'))
  $('#new-audience').addEventListener('click', () => openDraftModal('audience'))
  $('#draft-form').addEventListener('submit', saveDraft)
  $('#close-draft').addEventListener('click', closeDraftModal)
  $('#cancel-draft').addEventListener('click', closeDraftModal)
  $('#delete-draft').addEventListener('click', () => requestDeleteDraft($('#draft-id').value))
  $('#draft-modal').addEventListener('click', (event) => { if (event.target.id === 'draft-modal') closeDraftModal() })
  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return
    if (!$('#confirm-modal').classList.contains('hidden')) closeConfirmModal()
    else if (!$('#draft-modal').classList.contains('hidden')) closeDraftModal()
  })
  $$('[data-close-output]').forEach((button) => button.addEventListener('click', () => $(`#${button.dataset.closeOutput}`).classList.add('hidden')))
}

bindEvents()
refreshAll()
