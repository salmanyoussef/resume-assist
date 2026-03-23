import { useState, useEffect, useRef } from 'react'

const API = '/api'

async function api(path, options = {}) {
  const res = await fetch(`${API}${path}`, {
    headers: { 'Content-Type': 'application/json', ...options.headers },
    ...options,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || res.statusText)
  }
  return res.json()
}

const EXPERIENCE_TYPE_LABELS = {
  job: 'Job experience',
  project: 'Project',
  competition: 'Competition',
  certificate: 'Certificate',
  education: 'Education',
  other: 'Other',
}

/** One line per bullet in stored content; strips leading •, -, *, or 1. style markers. */
function ExperienceContentBullets({ text }) {
  if (!text || !text.trim()) {
    return <p className="exp-content-empty muted">—</p>
  }
  const lines = text
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean)
  return (
    <ul className="exp-content-bullets">
      {lines.map((line, i) => {
        const cleaned = line
          .replace(/^[\u2022•\-\*]\s*/, '')
          .replace(/^\d+[\.)]\s*/, '')
        return <li key={i}>{cleaned}</li>
      })}
    </ul>
  )
}

export default function App() {
  // --- Experience: Add
  const [expType, setExpType] = useState('job')
  const [expTypes, setExpTypes] = useState([])
  const [expTitle, setExpTitle] = useState('')
  const [expCompany, setExpCompany] = useState('')
  const [expDates, setExpDates] = useState('')
  const [expContent, setExpContent] = useState('')
  const [expSkills, setExpSkills] = useState('')  // comma-separated for form
  const [expStatus, setExpStatus] = useState('')
  /** Inline edit in experience list: full draft fields */
  const [inlineEdit, setInlineEdit] = useState(null)
  const [inlineSaving, setInlineSaving] = useState(false)
  // Single experience free-form: "Input one experience"
  const [rawText, setRawText] = useState('')
  const [extractLoading, setExtractLoading] = useState(false)
  const [lastExtracted, setLastExtracted] = useState(null)
  // Many experiences free-form: "Input many experiences together"
  const [rawTextMany, setRawTextMany] = useState('')
  const [extractManyLoading, setExtractManyLoading] = useState(false)
  const [lastManyResult, setLastManyResult] = useState(null)

  // --- Experience: List (view/modify)
  const [experiences, setExperiences] = useState([])
  const [loadingExperiences, setLoadingExperiences] = useState(false)
  /** Per-experience draft for linked testimonials: { [experienceUuid]: { quote, author, author_title } } */
  const [testimonialDrafts, setTestimonialDrafts] = useState({})
  const [testimonialSavingId, setTestimonialSavingId] = useState(null)

  // --- Cover letter sample (optional)
  const [coverLetterContent, setCoverLetterContent] = useState('')
  const [coverLetterStatus, setCoverLetterStatus] = useState('')
  const [coverLetterSamples, setCoverLetterSamples] = useState([])
  const [loadingCoverLetterSamples, setLoadingCoverLetterSamples] = useState(false)

  // --- Career profiles (personas / lanes)
  const [careerProfiles, setCareerProfiles] = useState([])
  const [newProfileName, setNewProfileName] = useState('')
  const [newProfileDescription, setNewProfileDescription] = useState('')
  const [profileSaving, setProfileSaving] = useState(false)
  /** When adding experiences (any path), optional profile tags; empty = global (all profiles) */
  const [newExpProfileIds, setNewExpProfileIds] = useState([])
  const [generateProfileId, setGenerateProfileId] = useState('')
  const [experienceListProfileFilter, setExperienceListProfileFilter] = useState('')

  // --- Generate: job title, posting, optional org + choices
  const [jobTitle, setJobTitle] = useState('')
  const [jobPosting, setJobPosting] = useState('')
  const [organizationInfo, setOrganizationInfo] = useState('')
  const [wantResume, setWantResume] = useState(true)
  const [wantCoverLetter, setWantCoverLetter] = useState(true)
  const [topK, setTopK] = useState(10)
  const [useTone, setUseTone] = useState(true)
  const [summary, setSummary] = useState('')
  const [skills, setSkills] = useState('')
  const [education, setEducation] = useState('')
  const [generatedResume, setGeneratedResume] = useState('')
  const [generatedLetter, setGeneratedLetter] = useState('')
  const [generateLoading, setGenerateLoading] = useState(false)
  const [generateError, setGenerateError] = useState('')
  /** Grouped by job posting: { jobs: [], ungrouped: { resumes, cover_letters } } */
  const [applicationTree, setApplicationTree] = useState({
    jobs: [],
    ungrouped: { resumes: [], cover_letters: [] },
  })
  const [loadingGeneratedDocs, setLoadingGeneratedDocs] = useState(false)
  /** Inline editor for generated history: replaces window.prompt */
  const [generatedDocEditor, setGeneratedDocEditor] = useState(null)
  const [generatedDocEditorSaving, setGeneratedDocEditorSaving] = useState(false)
  const [generatedDocEditorError, setGeneratedDocEditorError] = useState('')
  const generatedEditorTextareaRef = useRef(null)

  useEffect(() => {
    api('/experience/types').then((d) => setExpTypes(d.types || []))
  }, [])

  const loadCareerProfiles = async () => {
    try {
      const d = await api('/profiles')
      setCareerProfiles(d.profiles || [])
    } catch {
      setCareerProfiles([])
    }
  }

  useEffect(() => {
    loadCareerProfiles()
  }, [])

  const profileNameById = (id) => careerProfiles.find((p) => p.uuid === id)?.name || id.slice(0, 8)

  const toggleNewExpProfile = (pid) => {
    setNewExpProfileIds((prev) =>
      prev.includes(pid) ? prev.filter((x) => x !== pid) : [...prev, pid]
    )
  }

  const toggleInlineProfile = (pid) => {
    setInlineEdit((prev) => {
      if (!prev) return prev
      const ids = Array.isArray(prev.profile_ids) ? prev.profile_ids : []
      const next = ids.includes(pid) ? ids.filter((x) => x !== pid) : [...ids, pid]
      return { ...prev, profile_ids: next }
    })
  }

  const addCareerProfile = async () => {
    if (!newProfileName.trim()) return
    setProfileSaving(true)
    setExpStatus('')
    try {
      await api('/profiles', {
        method: 'POST',
        body: JSON.stringify({
          name: newProfileName.trim(),
          description: (newProfileDescription || '').trim(),
        }),
      })
      setNewProfileName('')
      setNewProfileDescription('')
      setExpStatus('Profile created.')
      loadCareerProfiles()
    } catch (e) {
      setExpStatus(`Error: ${e.message}`)
    } finally {
      setProfileSaving(false)
    }
  }

  const deleteCareerProfile = async (id) => {
    if (!window.confirm('Delete this profile? Experiences tagged only with it will lose that tag (they become more global).')) return
    setExpStatus('')
    try {
      await api(`/profiles/${id}`, { method: 'DELETE' })
      setExpStatus('Profile deleted.')
      if (generateProfileId === id) setGenerateProfileId('')
      if (experienceListProfileFilter === id) setExperienceListProfileFilter('')
      setNewExpProfileIds((prev) => prev.filter((x) => x !== id))
      loadCareerProfiles()
      loadExperiences()
    } catch (e) {
      setExpStatus(`Error: ${e.message}`)
    }
  }

  const NewExperienceProfilePick = () =>
    careerProfiles.length ? (
      <div className="profile-pick">
        <span className="inline-label">Tag for career profiles (optional)</span>
        <p className="user-tip muted" style={{ marginTop: 0 }}>
          Uncheck all to keep this experience <strong>global</strong> (used for every profile). Otherwise it appears only when that profile is selected for generation—or always if it shares a tag with the active profile.
        </p>
        <div className="profile-checkbox-row">
          {careerProfiles.map((p) => (
            <label key={p.uuid} className="checkbox-label profile-checkbox-label">
              <input
                type="checkbox"
                checked={newExpProfileIds.includes(p.uuid)}
                onChange={() => toggleNewExpProfile(p.uuid)}
              />
              {p.name}
            </label>
          ))}
        </div>
      </div>
    ) : null

  useEffect(() => {
    if (!generatedDocEditor) return
    generatedEditorTextareaRef.current?.focus()
    const prevOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const onKey = (e) => {
      if (e.key === 'Escape') {
        setGeneratedDocEditor(null)
        setGeneratedDocEditorError('')
      }
    }
    window.addEventListener('keydown', onKey)
    return () => {
      document.body.style.overflow = prevOverflow
      window.removeEventListener('keydown', onKey)
    }
  }, [generatedDocEditor])

  const loadExperiences = async () => {
    setLoadingExperiences(true)
    try {
      const d = await api('/experience/all')
      setExperiences(d.experiences || [])
    } catch (e) {
      setExperiences([])
    } finally {
      setLoadingExperiences(false)
    }
  }

  const downloadExperiencesBackup = async () => {
    setExpStatus('')
    try {
      const res = await fetch(`${API}/experience/export`)
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: res.statusText }))
        throw new Error(err.detail || res.statusText)
      }
      const blob = await res.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      const date = new Date().toISOString().slice(0, 10)
      a.href = url
      a.download = `ressist-experiences-backup-${date}.json`
      document.body.appendChild(a)
      a.click()
      a.remove()
      URL.revokeObjectURL(url)
      setExpStatus('Downloaded JSON backup (profiles + experiences + testimonials).')
    } catch (e) {
      setExpStatus(`Backup failed: ${e.message}`)
    }
  }

  const skillsList = (s) => (typeof s === 'string' ? s.split(',').map((x) => x.trim()).filter(Boolean) : Array.isArray(s) ? s : [])

  const addExperience = async () => {
    if (!expContent.trim()) return
    setExpStatus('Adding…')
    try {
      await api('/experience/add', {
        method: 'POST',
        body: JSON.stringify({
          content: expContent,
          title: expTitle,
          company: expCompany,
          dates: expDates,
          type: expType,
          skills: skillsList(expSkills),
          profile_ids: newExpProfileIds,
        }),
      })
      setExpStatus('Added.')
      setExpContent('')
      setExpTitle('')
      setExpCompany('')
      setExpDates('')
      setExpType('job')
      setExpSkills('')
      loadExperiences()
    } catch (e) {
      setExpStatus(`Error: ${e.message}`)
    }
  }

  const deleteExperience = async (id) => {
    try {
      await api(`/experience/${id}`, { method: 'DELETE' })
      loadExperiences()
      if (inlineEdit?.uuid === id) setInlineEdit(null)
    } catch (e) {
      setExpStatus(`Error: ${e.message}`)
    }
  }

  const beginInlineEdit = (ex) => {
    setInlineEdit({
      uuid: ex.uuid,
      type: ex.type || 'job',
      title: ex.title || '',
      company: ex.company || '',
      dates: ex.dates || '',
      content: ex.content || '',
      skills: Array.isArray(ex.skills) ? ex.skills.join(', ') : '',
      profile_ids: Array.isArray(ex.profile_ids) ? [...ex.profile_ids] : [],
    })
    setExpStatus('')
  }

  const saveInlineEdit = async () => {
    if (!inlineEdit?.content?.trim()) return
    setInlineSaving(true)
    setExpStatus('')
    try {
      await api(`/experience/${inlineEdit.uuid}`, {
        method: 'PUT',
        body: JSON.stringify({
          content: inlineEdit.content,
          title: inlineEdit.title,
          company: inlineEdit.company,
          dates: inlineEdit.dates,
          type: inlineEdit.type,
          skills: skillsList(inlineEdit.skills),
          profile_ids: Array.isArray(inlineEdit.profile_ids) ? inlineEdit.profile_ids : [],
        }),
      })
      setInlineEdit(null)
      setExpStatus('Experience updated.')
      loadExperiences()
    } catch (e) {
      setExpStatus(`Error: ${e.message}`)
    } finally {
      setInlineSaving(false)
    }
  }

  const cancelInlineEdit = () => {
    setInlineEdit(null)
    setExpStatus('')
  }

  const testimonialDraft = (experienceId) =>
    testimonialDrafts[experienceId] || { quote: '', author: '', author_title: '' }

  const setTestimonialDraftField = (experienceId, field, value) => {
    setTestimonialDrafts((prev) => ({
      ...prev,
      [experienceId]: { ...testimonialDraft(experienceId), [field]: value },
    }))
  }

  const addTestimonial = async (experienceId) => {
    const d = testimonialDraft(experienceId)
    if (!d.quote?.trim()) return
    setTestimonialSavingId(experienceId)
    setExpStatus('')
    try {
      await api(`/experience/${experienceId}/testimonials`, {
        method: 'POST',
        body: JSON.stringify({
          quote: d.quote.trim(),
          author: (d.author || '').trim(),
          author_title: (d.author_title || '').trim(),
        }),
      })
      setTestimonialDrafts((prev) => ({
        ...prev,
        [experienceId]: { quote: '', author: '', author_title: '' },
      }))
      setExpStatus('Testimonial saved.')
      loadExperiences()
    } catch (e) {
      setExpStatus(`Error: ${e.message}`)
    } finally {
      setTestimonialSavingId(null)
    }
  }

  const deleteTestimonial = async (experienceId, testimonialId) => {
    setExpStatus('')
    try {
      await api(`/experience/${experienceId}/testimonials/${testimonialId}`, { method: 'DELETE' })
      setExpStatus('Testimonial removed.')
      loadExperiences()
    } catch (e) {
      setExpStatus(`Error: ${e.message}`)
    }
  }

  const setInlineField = (field, value) => {
    setInlineEdit((prev) => (prev ? { ...prev, [field]: value } : prev))
  }

  const addFromRawText = async () => {
    if (!rawText.trim()) return
    setExtractLoading(true)
    setLastExtracted(null)
    setExpStatus('')
    try {
      const d = await api('/experience/add-from-text', {
        method: 'POST',
        body: JSON.stringify({ raw_text: rawText, profile_ids: newExpProfileIds }),
      })
      setLastExtracted(d.extracted)
      setRawText('')
      setExpStatus('Added from free-form text.')
      loadExperiences()
    } catch (e) {
      setExpStatus(`Error: ${e.message}`)
    } finally {
      setExtractLoading(false)
    }
  }

  const addManyFromRawText = async () => {
    if (!rawTextMany.trim()) return
    setExtractManyLoading(true)
    setLastManyResult(null)
    setExpStatus('')
    try {
      const d = await api('/experience/add-many-from-text', {
        method: 'POST',
        body: JSON.stringify({ raw_text: rawTextMany, profile_ids: newExpProfileIds }),
      })
      setLastManyResult(d)
      setRawTextMany('')
      setExpStatus(d.added ? `Added ${d.added} experience(s).` : 'No experiences found.')
      loadExperiences()
    } catch (e) {
      setExpStatus(`Error: ${e.message}`)
    } finally {
      setExtractManyLoading(false)
    }
  }

  const addCoverLetterSample = async () => {
    if (!coverLetterContent.trim()) return
    setCoverLetterStatus('Adding…')
    try {
      await api('/experience/cover-letter-sample/add', {
        method: 'POST',
        body: JSON.stringify({ content: coverLetterContent }),
      })
      setCoverLetterStatus('Added.')
      setCoverLetterContent('')
      loadCoverLetterSamples()
    } catch (e) {
      setCoverLetterStatus(`Error: ${e.message}`)
    }
  }

  const loadCoverLetterSamples = async () => {
    setLoadingCoverLetterSamples(true)
    try {
      const d = await api('/experience/cover-letter-samples/full')
      setCoverLetterSamples(d.samples || [])
    } catch (e) {
      setCoverLetterSamples([])
      setCoverLetterStatus(`Error: ${e.message}`)
    } finally {
      setLoadingCoverLetterSamples(false)
    }
  }

  const deleteCoverLetterSample = async (id) => {
    try {
      await api(`/experience/cover-letter-sample/${id}`, { method: 'DELETE' })
      loadCoverLetterSamples()
    } catch (e) {
      setCoverLetterStatus(`Error: ${e.message}`)
    }
  }

  const generate = async () => {
    if (!jobPosting.trim() && !jobTitle.trim()) return
    setGenerateError('')
    setGenerateLoading(true)
    setGeneratedResume('')
    setGeneratedLetter('')
    try {
      const d = await api('/generate', {
        method: 'POST',
        body: JSON.stringify({
          job_title: jobTitle,
          job_posting: jobPosting,
          organization_info: organizationInfo,
          want_resume: wantResume,
          want_cover_letter: wantCoverLetter,
          top_k: topK,
          use_tone: useTone,
          summary,
          skills,
          education,
          profile_id: generateProfileId || '',
        }),
      })
      if (d.resume_text != null) setGeneratedResume(d.resume_text)
      if (d.cover_letter != null) setGeneratedLetter(d.cover_letter)
      loadGeneratedDocs()
    } catch (e) {
      setGenerateError(e.message)
    } finally {
      setGenerateLoading(false)
    }
  }

  const loadGeneratedDocs = async () => {
    setLoadingGeneratedDocs(true)
    try {
      const d = await api('/job-postings/tree')
      setApplicationTree({
        jobs: d.jobs || [],
        ungrouped: d.ungrouped || { resumes: [], cover_letters: [] },
      })
    } catch (e) {
      setGenerateError(`Could not load generated docs: ${e.message}`)
    } finally {
      setLoadingGeneratedDocs(false)
    }
  }

  const deleteJobPosting = async (jobId) => {
    if (
      !window.confirm(
        'Delete this job posting and every resume and cover letter saved under it? This cannot be undone.'
      )
    )
      return
    try {
      await api(`/job-postings/${jobId}`, { method: 'DELETE' })
      await loadGeneratedDocs()
    } catch (e) {
      setGenerateError(e.message)
    }
  }

  const deleteGeneratedResume = async (id) => {
    await api(`/generated/resume/${id}`, { method: 'DELETE' })
    loadGeneratedDocs()
  }

  const deleteGeneratedCoverLetter = async (id) => {
    await api(`/generated/cover-letter/${id}`, { method: 'DELETE' })
    loadGeneratedDocs()
  }

  const displayJobHeading = (job) => {
    const t = (job.job_title || '').trim()
    if (t) return t
    const snap = job.snapshot || ''
    const m = snap.match(/^## Job title\s*\n+\s*(.+)$/im)
    if (m) return m[1].trim().slice(0, 200)
    const d = (job.job_description || '').trim()
    if (d) return d.length > 120 ? `${d.slice(0, 120)}…` : d
    return 'Untitled job'
  }

  const formatDocWhen = (iso) => {
    if (!iso) return ''
    try {
      return new Date(iso).toLocaleString()
    } catch {
      return iso
    }
  }

  const openEditGeneratedResume = (item, jobSnapshot = '') => {
    setGeneratedDocEditorError('')
    setGeneratedDocEditor({
      kind: 'resume',
      uuid: item.uuid,
      draft: item.content || '',
      jobPosting: item.job_posting || jobSnapshot || '',
    })
  }

  const openEditGeneratedCoverLetter = (item, jobSnapshot = '') => {
    setGeneratedDocEditorError('')
    setGeneratedDocEditor({
      kind: 'cover-letter',
      uuid: item.uuid,
      draft: item.content || '',
      jobPosting: item.job_posting || jobSnapshot || '',
    })
  }

  const closeEditGenerated = () => {
    if (generatedDocEditorSaving) return
    setGeneratedDocEditor(null)
    setGeneratedDocEditorError('')
  }

  const filteredExperiences = experiences.filter((ex) => {
    if (!experienceListProfileFilter) return true
    const pids = ex.profile_ids
    if (!Array.isArray(pids) || pids.length === 0) return true
    return pids.includes(experienceListProfileFilter)
  })

  const saveEditGenerated = async () => {
    if (!generatedDocEditor) return
    const { kind, uuid, draft } = generatedDocEditor
    if (!draft.trim()) {
      setGeneratedDocEditorError('Content cannot be empty.')
      return
    }
    setGeneratedDocEditorSaving(true)
    setGeneratedDocEditorError('')
    try {
      const path =
        kind === 'resume'
          ? `/generated/resume/${uuid}`
          : `/generated/cover-letter/${uuid}`
      await api(path, {
        method: 'PUT',
        body: JSON.stringify({ content: draft }),
      })
      setGeneratedDocEditor(null)
      await loadGeneratedDocs()
    } catch (e) {
      setGeneratedDocEditorError(e.message || String(e))
    } finally {
      setGeneratedDocEditorSaving(false)
    }
  }

  return (
    <div className="app">
      <h1>Ressist</h1>
      <p className="tagline">
        Enter a job title and description (plus optional organization hints) and generate a tailored resume and/or cover letter from your stored experience.
      </p>

      {/* ---------- Career profiles ---------- */}
      <section className="section">
        <h2>Career profiles</h2>
        <p className="section-desc">
          Create personas (e.g. <strong>AI engineer</strong>, <strong>Cybersecurity specialist</strong>, <strong>Tutor</strong>). Tag experiences with one or more profiles, or leave tags empty for <strong>global</strong> entries that apply everywhere. When generating, pick a profile to focus retrieval and resume context—or leave &ldquo;All experiences&rdquo; for no filter.
        </p>
        <div className="profile-create-row">
          <label className="inline-label">New profile name</label>
          <input
            type="text"
            value={newProfileName}
            onChange={(e) => setNewProfileName(e.target.value)}
            placeholder="e.g. AI Engineer"
          />
          <label className="inline-label">Description (optional — helps the resume/cover letter models)</label>
          <textarea
            value={newProfileDescription}
            onChange={(e) => setNewProfileDescription(e.target.value)}
            placeholder="e.g. ML systems, LLM apps, research engineering — emphasize depth in NLP and production deployment."
            rows={3}
            style={{ minHeight: 70 }}
          />
          <button className="btn btn-secondary" type="button" onClick={addCareerProfile} disabled={!newProfileName.trim() || profileSaving}>
            {profileSaving ? 'Saving…' : 'Add profile'}
          </button>
        </div>
        {careerProfiles.length > 0 && (
          <ul className="career-profile-list">
            {careerProfiles.map((p) => (
              <li key={p.uuid} className="career-profile-item">
                <div>
                  <strong>{p.name}</strong>
                  {p.description && <p className="career-profile-desc muted">{p.description}</p>}
                </div>
                <button type="button" className="btn-small btn-danger" onClick={() => deleteCareerProfile(p.uuid)}>
                  Delete
                </button>
              </li>
            ))}
          </ul>
        )}
        {careerProfiles.length === 0 && (
          <p className="status muted">No profiles yet. Add one above to start tagging experiences.</p>
        )}
      </section>

      {/* ---------- Experience: Free-form first ---------- */}
      <section className="section">
        <h2>Input one experience</h2>
        <p className="section-desc">
          Paste a single block of text describing <strong>one</strong> experience (e.g. one job or one project). The AI extracts title, company, dates, skills, and formats the <strong>description as resume-style bullet points</strong> (• one achievement or responsibility per line).
        </p>
        <p className="user-tip">Include dates for this experience (e.g. start–end or “current” if still working) so the system can integrate it into the database more easily.</p>
        <NewExperienceProfilePick />
        <textarea
          value={rawText}
          onChange={(e) => setRawText(e.target.value)}
          placeholder="Paste one experience in any order, e.g.&#10;Security Engineer at Acme 2021-2023. Built SIEM pipelines, used Wireshark and Zeek, Python and Bash. Incident response, threat detection..."
          style={{ minHeight: 100 }}
        />
        <button className="btn btn-secondary" onClick={addFromRawText} disabled={!rawText.trim() || extractLoading}>
          {extractLoading ? 'Extracting & adding…' : 'Extract and add'}
        </button>
        {lastExtracted && (
          <div className="extracted-preview">
            <p className="status">Extracted: <strong>{lastExtracted.title || '—'}</strong> {lastExtracted.company && `at ${lastExtracted.company}`} {lastExtracted.dates && `(${lastExtracted.dates})`}. Type: {lastExtracted.type}. Skills: {Array.isArray(lastExtracted.skills) ? lastExtracted.skills.join(', ') : '—'}</p>
          </div>
        )}

        <hr className="section-hr" />
        <h3 className="subsection-title">Input many experiences together</h3>
        <p className="section-desc">
          Paste text that contains <strong>multiple</strong> experiences (e.g. several jobs, projects, and education in one block). The AI will (1) detect how many experiences there are, (2) split the text into one block per experience, and (3) extract and add each to your dataset.
        </p>
        <p className="user-tip">Include dates for each experience (e.g. start–end or “current” if still working) so the system can integrate them into the database more easily.</p>
        <NewExperienceProfilePick />
        <textarea
          value={rawTextMany}
          onChange={(e) => setRawTextMany(e.target.value)}
          placeholder="Paste multiple experiences in one block, e.g.&#10;Security Engineer at Acme 2021-2023. SIEM, Python.&#10;BSc Computer Science at MIT 2017-2021. Thesis on X.&#10;Hackathon XYZ 2020 – 2nd place. Built app with React..."
          style={{ minHeight: 140 }}
        />
        <button className="btn btn-secondary" onClick={addManyFromRawText} disabled={!rawTextMany.trim() || extractManyLoading}>
          {extractManyLoading ? 'Detecting, extracting & adding…' : 'Extract and add all'}
        </button>
        {lastManyResult && lastManyResult.added > 0 && (
          <div className="extracted-preview">
            <p className="status"><strong>Added {lastManyResult.added} experience(s):</strong></p>
            <ul className="extracted-many-list">
              {lastManyResult.experiences?.map((item, i) => (
                <li key={item.id}>
                  {item.extracted?.title || '—'} {item.extracted?.company && `at ${item.extracted.company}`} {item.extracted?.dates && `(${item.extracted.dates})`}
                </li>
              ))}
            </ul>
          </div>
        )}
        {expStatus && <p className="status">{expStatus}</p>}
      </section>

      {/* ---------- Experience: Add (structured) ---------- */}
      <section className="section">
        <details className="structured-accordion">
          <summary className="structured-accordion-summary">
            <span>Add experience (structured form)</span>
            <span className="structured-accordion-arrow" aria-hidden="true">▸</span>
          </summary>
          <div className="structured-accordion-content">
            <p className="section-desc">
              Prefer forms? Fill in the fields below to add one experience manually.
            </p>
            <label>Type</label>
            <select
              value={expType}
              onChange={(e) => setExpType(e.target.value)}
              className="select"
            >
              {(expTypes.length ? expTypes : ['job', 'project', 'competition', 'certificate', 'education', 'other']).map((t) => (
                <option key={t} value={t}>{EXPERIENCE_TYPE_LABELS[t] || t}</option>
              ))}
            </select>
            <label>Title</label>
            <input
              type="text"
              value={expTitle}
              onChange={(e) => setExpTitle(e.target.value)}
              placeholder="e.g. Senior Engineer, BSc Computer Science"
            />
            <label>Company / Institution</label>
            <input
              type="text"
              value={expCompany}
              onChange={(e) => setExpCompany(e.target.value)}
              placeholder="e.g. Acme Inc, MIT"
            />
            <label>Dates</label>
            <input
              type="text"
              value={expDates}
              onChange={(e) => setExpDates(e.target.value)}
              placeholder="e.g. 2020 – 2023 or Present"
            />
            <p className="user-tip">Make sure to include dates for this experience (e.g. start–end or “current” if still working) so the system can integrate it into the database more easily.</p>
            <label>Skills (comma-separated tags)</label>
            <input
              type="text"
              value={expSkills}
              onChange={(e) => setExpSkills(e.target.value)}
              placeholder="e.g. Python, Wireshark, TensorFlow, AWS EC2, Threat Detection"
            />
            <NewExperienceProfilePick />
            <label>Content (required)</label>
            <textarea
              value={expContent}
              onChange={(e) => setExpContent(e.target.value)}
              placeholder="Describe responsibilities, tech stack, achievements..."
            />
            <div className="row-buttons">
              <button className="btn" onClick={addExperience} disabled={!expContent.trim()}>
                Add experience
              </button>
            </div>
          </div>
        </details>
      </section>

      {/* ---------- Experience: View / Modify ---------- */}
      <section className="section">
        <h2>View / modify experience</h2>
        <p className="section-desc">
          Everything in your database. Click a row to expand. Tag experiences with <strong>career profiles</strong> so generation can focus on one lane, or leave untagged for global use. You can link <strong>testimonials</strong> to each experience. Click <strong>Edit</strong> to change an entry (including profile tags), or delete it. Use <strong>Download JSON backup</strong> to save profiles, experiences, and testimonials to a file.
        </p>
        <div className="row-buttons experience-toolbar">
          <button className="btn btn-secondary" onClick={loadExperiences} disabled={loadingExperiences}>
            {loadingExperiences ? 'Loading…' : 'Refresh list'}
          </button>
          <button className="btn btn-secondary" type="button" onClick={downloadExperiencesBackup}>
            Download JSON backup
          </button>
          {careerProfiles.length > 0 && (
            <label className="profile-filter-label">
              Filter list
              <select
                className="select profile-filter-select"
                value={experienceListProfileFilter}
                onChange={(e) => setExperienceListProfileFilter(e.target.value)}
              >
                <option value="">All experiences</option>
                {careerProfiles.map((p) => (
                  <option key={p.uuid} value={p.uuid}>
                    {p.name} only (+ global)
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
        {experiences.length > 0 && filteredExperiences.length === 0 && (
          <p className="status muted">No experiences match this filter (remember: untagged entries are global and always match).</p>
        )}
        {filteredExperiences.length > 0 && (
          <ul className="experience-list">
            {filteredExperiences.map((ex) => (
              <li key={ex.uuid} className="experience-item">
                {inlineEdit?.uuid === ex.uuid ? (
                  <div className="experience-inline-form experience-card-shell">
                    <label className="inline-label">Type</label>
                    <select
                      className="select inline-select"
                      value={inlineEdit.type}
                      onChange={(e) => setInlineField('type', e.target.value)}
                    >
                      {(expTypes.length ? expTypes : ['job', 'project', 'competition', 'certificate', 'education', 'other']).map((t) => (
                        <option key={t} value={t}>{EXPERIENCE_TYPE_LABELS[t] || t}</option>
                      ))}
                    </select>
                    <label className="inline-label">Title</label>
                    <input
                      type="text"
                      value={inlineEdit.title}
                      onChange={(e) => setInlineField('title', e.target.value)}
                    />
                    <label className="inline-label">Company / Institution</label>
                    <input
                      type="text"
                      value={inlineEdit.company}
                      onChange={(e) => setInlineField('company', e.target.value)}
                    />
                    <label className="inline-label">Dates</label>
                    <input
                      type="text"
                      value={inlineEdit.dates}
                      onChange={(e) => setInlineField('dates', e.target.value)}
                    />
                    <label className="inline-label">Skills (comma-separated)</label>
                    <input
                      type="text"
                      value={inlineEdit.skills}
                      onChange={(e) => setInlineField('skills', e.target.value)}
                    />
                    {careerProfiles.length > 0 && (
                      <>
                        <label className="inline-label">Career profiles (unchecked = not tagged; all unchecked = global)</label>
                        <div className="profile-checkbox-row">
                          {careerProfiles.map((p) => (
                            <label key={p.uuid} className="checkbox-label profile-checkbox-label">
                              <input
                                type="checkbox"
                                checked={(inlineEdit.profile_ids || []).includes(p.uuid)}
                                onChange={() => toggleInlineProfile(p.uuid)}
                              />
                              {p.name}
                            </label>
                          ))}
                        </div>
                      </>
                    )}
                    <label className="inline-label">Content (resume bullets: one • line per point)</label>
                    <textarea
                      className="inline-content-textarea"
                      value={inlineEdit.content}
                      onChange={(e) => setInlineField('content', e.target.value)}
                      rows={10}
                    />
                    <div className="item-actions inline-form-actions">
                      <button type="button" className="btn-small btn-inline-save" onClick={saveInlineEdit} disabled={inlineSaving || !inlineEdit.content.trim()}>
                        {inlineSaving ? 'Saving…' : 'Save changes'}
                      </button>
                      <button type="button" className="btn-small btn-secondary" onClick={cancelInlineEdit} disabled={inlineSaving}>
                        Cancel
                      </button>
                      <button type="button" className="btn-small btn-danger" onClick={() => deleteExperience(ex.uuid)} disabled={inlineSaving}>
                        Delete
                      </button>
                    </div>
                  </div>
                ) : (
                  <details className="experience-card-details">
                    <summary className="experience-card-summary">
                      <span className="exp-type">{EXPERIENCE_TYPE_LABELS[ex.type] || ex.type}</span>
                      <span className="exp-title">{ex.title || '—'}</span>
                      {(ex.company || ex.dates) && (
                        <span className="experience-card-summary-meta">
                          {[ex.company, ex.dates].filter(Boolean).join(' · ')}
                        </span>
                      )}
                    </summary>
                    <div className="experience-card-body">
                      {Array.isArray(ex.skills) && ex.skills.length > 0 && (
                        <div className="exp-skills">
                          {ex.skills.map((sk) => (
                            <span key={sk} className="skill-tag">{sk}</span>
                          ))}
                        </div>
                      )}
                      {Array.isArray(ex.profile_ids) && ex.profile_ids.length > 0 && (
                        <div className="exp-profiles">
                          {ex.profile_ids.map((pid) => (
                            <span key={pid} className="profile-tag">{profileNameById(pid)}</span>
                          ))}
                        </div>
                      )}
                      <div className="exp-content-display">
                        <ExperienceContentBullets text={ex.content} />
                      </div>
                      <div className="exp-testimonials-block">
                        <h4 className="exp-testimonials-heading">Testimonials</h4>
                        <p className="exp-testimonials-hint muted">Optional quotes tied to this experience (shown in resume context).</p>
                        {Array.isArray(ex.testimonials) && ex.testimonials.length > 0 && (
                          <ul className="exp-testimonial-list">
                            {ex.testimonials.map((t) => (
                              <li key={t.uuid} className="exp-testimonial-item">
                                <blockquote className="exp-testimonial-quote">{t.content}</blockquote>
                                {(t.author || t.author_title) && (
                                  <p className="exp-testimonial-attribution">
                                    {[t.author, t.author_title].filter(Boolean).join(' — ')}
                                  </p>
                                )}
                                <button
                                  type="button"
                                  className="btn-small btn-danger exp-testimonial-remove"
                                  onClick={() => deleteTestimonial(ex.uuid, t.uuid)}
                                >
                                  Remove
                                </button>
                              </li>
                            ))}
                          </ul>
                        )}
                        <div className="exp-testimonial-add">
                          <label className="inline-label">Quote</label>
                          <textarea
                            className="exp-testimonial-quote-input"
                            rows={3}
                            placeholder="What they said about your work…"
                            value={testimonialDraft(ex.uuid).quote}
                            onChange={(e) => setTestimonialDraftField(ex.uuid, 'quote', e.target.value)}
                          />
                          <label className="inline-label">Author (optional)</label>
                          <input
                            type="text"
                            placeholder="e.g. Jane Doe"
                            value={testimonialDraft(ex.uuid).author}
                            onChange={(e) => setTestimonialDraftField(ex.uuid, 'author', e.target.value)}
                          />
                          <label className="inline-label">Their role / relation (optional)</label>
                          <input
                            type="text"
                            placeholder="e.g. Engineering Manager, Client PM"
                            value={testimonialDraft(ex.uuid).author_title}
                            onChange={(e) => setTestimonialDraftField(ex.uuid, 'author_title', e.target.value)}
                          />
                          <button
                            type="button"
                            className="btn-small btn-secondary"
                            disabled={!testimonialDraft(ex.uuid).quote?.trim() || testimonialSavingId === ex.uuid}
                            onClick={() => addTestimonial(ex.uuid)}
                          >
                            {testimonialSavingId === ex.uuid ? 'Saving…' : 'Add testimonial'}
                          </button>
                        </div>
                      </div>
                      <div className="item-actions">
                        <button type="button" className="btn-small btn-secondary" onClick={() => beginInlineEdit(ex)}>Edit</button>
                        <button type="button" className="btn-small btn-danger" onClick={() => deleteExperience(ex.uuid)}>Delete</button>
                      </div>
                    </div>
                  </details>
                )}
              </li>
            ))}
          </ul>
        )}
        {!loadingExperiences && experiences.length === 0 && (
          <p className="status muted">No experiences yet. Add some above.</p>
        )}
      </section>

      {/* ---------- Cover letter sample (optional) ---------- */}
      <section className="section">
        <h2>Cover letter sample (optional)</h2>
        <p className="section-desc">Paste a past cover letter to match your tone when generating new ones.</p>
        <textarea
          value={coverLetterContent}
          onChange={(e) => setCoverLetterContent(e.target.value)}
          placeholder="Paste a cover letter you've written..."
        />
        <div className="row-buttons">
          <button className="btn btn-secondary" onClick={addCoverLetterSample} disabled={!coverLetterContent.trim()}>
            Add sample
          </button>
          <button className="btn btn-secondary" onClick={loadCoverLetterSamples} disabled={loadingCoverLetterSamples}>
            {loadingCoverLetterSamples ? 'Loading…' : 'View samples'}
          </button>
        </div>
        {coverLetterStatus && <p className="status">{coverLetterStatus}</p>}
        {coverLetterSamples.length > 0 && (
          <ul className="cover-letter-sample-list">
            {coverLetterSamples.map((s) => (
              <li key={s.uuid} className="cover-letter-sample-item">
                <p className="cover-letter-sample-preview">
                  {s.content?.slice(0, 220)}{s.content?.length > 220 ? '…' : ''}
                </p>
                <div className="item-actions">
                  <button
                    type="button"
                    className="btn-small btn-danger"
                    onClick={() => deleteCoverLetterSample(s.uuid)}
                  >
                    Delete
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
        {!loadingCoverLetterSamples && coverLetterSamples.length === 0 && (
          <p className="status muted">No saved cover letter samples loaded.</p>
        )}
      </section>

      {/* ---------- Generate: job posting + resume / cover letter ---------- */}
      <section className="section section-generate">
        <h2>Generate from job posting</h2>
        <p className="section-desc">
          Add the role title and job description (both are sent to the models). Optionally paste organization / client hints (e.g. size, platform spend on job boards). Hybrid search uses 70% vector similarity and 30% keyword (BM25).
        </p>
        <label>Job title</label>
        <input
          type="text"
          value={jobTitle}
          onChange={(e) => setJobTitle(e.target.value)}
          placeholder="e.g. Senior Backend Engineer — long-term contract"
        />
        <label>Job description</label>
        <textarea
          value={jobPosting}
          onChange={(e) => setJobPosting(e.target.value)}
          placeholder="Paste the full job description here. (If you only have a title, fill that above and add any details you can.)"
        />
        <details className="optional-fields">
          <summary>Optional: organization / client information</summary>
          <p className="user-tip">
            Some job boards hide the company name but show hints (e.g. company size, total spend, &ldquo;Payment verified&rdquo;). Paste that here — it is used only as extra context for tone and fit, not as hard requirements.
          </p>
          <textarea
            value={organizationInfo}
            onChange={(e) => setOrganizationInfo(e.target.value)}
            placeholder="e.g. Mid-size company · $50K+ spent on platform · US-based team"
            style={{ minHeight: 70 }}
          />
        </details>
        <div className="checkboxes">
          <label className="checkbox-label">
            <input type="checkbox" checked={wantResume} onChange={(e) => setWantResume(e.target.checked)} />
            Generate resume
          </label>
          <label className="checkbox-label">
            <input type="checkbox" checked={wantCoverLetter} onChange={(e) => setWantCoverLetter(e.target.checked)} />
            Generate cover letter
          </label>
        </div>
        {careerProfiles.length > 0 && (
          <>
            <label>Career profile for this generation</label>
            <select
              className="select"
              value={generateProfileId}
              onChange={(e) => setGenerateProfileId(e.target.value)}
            >
              <option value="">All experiences (no profile filter)</option>
              {careerProfiles.map((p) => (
                <option key={p.uuid} value={p.uuid}>{p.name}</option>
              ))}
            </select>
            <p className="user-tip muted">Uses only experiences tagged for this profile, plus any <strong>global</strong> (untagged) entries.</p>
          </>
        )}
        <label>Top-k experiences (for cover letter)</label>
        <input type="number" min={1} max={30} value={topK} onChange={(e) => setTopK(Number(e.target.value))} />
        <label className="checkbox-label">
          <input type="checkbox" checked={useTone} onChange={(e) => setUseTone(e.target.checked)} />
          Use my tone from past cover letters
        </label>
        <details className="optional-fields">
          <summary>Optional: summary, skills, education (for resume)</summary>
          <label>Summary</label>
          <textarea value={summary} onChange={(e) => setSummary(e.target.value)} placeholder="2–3 sentence summary" style={{ minHeight: 50 }} />
          <label>Skills</label>
          <textarea value={skills} onChange={(e) => setSkills(e.target.value)} placeholder="e.g. Python, React, AWS" style={{ minHeight: 50 }} />
          <label>Education</label>
          <textarea value={education} onChange={(e) => setEducation(e.target.value)} placeholder="Degree, institution, year" style={{ minHeight: 50 }} />
        </details>
        <button
          className="btn btn-generate"
          onClick={generate}
          disabled={
            (!jobPosting.trim() && !jobTitle.trim()) ||
            (!wantResume && !wantCoverLetter) ||
            generateLoading
          }
        >
          {generateLoading ? 'Generating…' : 'Generate'}
        </button>
        {generateError && <p className="status error">{generateError}</p>}
        {(generatedResume || generatedLetter) && (
          <div className="outputs">
            {generatedResume && (
              <div className="output-block">
                <h3>Resume</h3>
                <div className="output">{generatedResume}</div>
              </div>
            )}
            {generatedLetter && (
              <div className="output-block">
                <h3>Cover letter</h3>
                <div className="output">{generatedLetter}</div>
              </div>
            )}
          </div>
        )}
      </section>

      {/* ---------- Generated docs history (grouped by job posting) ---------- */}
      <section className="section">
        <h2>Generated history</h2>
        <p className="section-desc">
          Each time you generate, a <strong>job posting</strong> record is saved. Expand a job to see its resumes and cover letters, or delete the whole job (and all linked documents) at once.
        </p>
        <button className="btn btn-secondary" onClick={loadGeneratedDocs} disabled={loadingGeneratedDocs}>
          {loadingGeneratedDocs ? 'Loading…' : 'Refresh history'}
        </button>

        {!loadingGeneratedDocs &&
          (!applicationTree.jobs || applicationTree.jobs.length === 0) &&
          !(applicationTree.ungrouped?.resumes?.length || applicationTree.ungrouped?.cover_letters?.length) ? (
          <p className="status muted" style={{ marginTop: '1rem' }}>
            No saved job postings yet. Generate a resume or cover letter, then refresh.
          </p>
        ) : null}

        {!loadingGeneratedDocs && applicationTree.jobs && applicationTree.jobs.length > 0 ? (
          <ul className="job-app-list">
            {(applicationTree.jobs || []).map((job) => (
              <li key={job.uuid} className="job-app-item">
                <details className="job-app-details">
                  <summary className="job-app-summary">
                    <span className="job-app-summary-main">
                      <span className="job-app-heading">{displayJobHeading(job)}</span>
                      <span className="job-app-meta">
                        {(job.resumes?.length || 0)} resume(s) · {(job.cover_letters?.length || 0)} cover letter(s)
                        {job.created_at ? ` · ${formatDocWhen(job.created_at)}` : ''}
                      </span>
                    </span>
                    <button
                      type="button"
                      className="btn-small btn-danger job-app-delete-btn"
                      onClick={(e) => {
                        e.preventDefault()
                        e.stopPropagation()
                        deleteJobPosting(job.uuid)
                      }}
                    >
                      Delete job
                    </button>
                  </summary>
                  <div className="job-app-body">
                    {job.snapshot ? (
                      <details className="job-snapshot-details">
                        <summary className="job-snapshot-summary">Saved job context (title, description, org)</summary>
                        <pre className="job-app-snapshot">{job.snapshot}</pre>
                      </details>
                    ) : null}

                    <h4 className="gen-doc-subheading">Resumes</h4>
                    {!job.resumes?.length ? (
                      <p className="status muted">None for this job.</p>
                    ) : (
                      <ul className="gen-doc-nested-list">
                        {job.resumes.map((item) => (
                          <li key={item.uuid}>
                            <details className="gen-doc-details">
                              <summary className="gen-doc-summary">
                                Resume — {formatDocWhen(item.created_at) || item.uuid.slice(0, 8)}
                              </summary>
                              <div className="output gen-doc-preview">{item.content}</div>
                              <div className="item-actions">
                                <button
                                  type="button"
                                  className="btn-small btn-secondary"
                                  onClick={() => openEditGeneratedResume(item, job.snapshot)}
                                >
                                  Edit
                                </button>
                                <button
                                  type="button"
                                  className="btn-small btn-danger"
                                  onClick={() => deleteGeneratedResume(item.uuid)}
                                >
                                  Delete
                                </button>
                              </div>
                            </details>
                          </li>
                        ))}
                      </ul>
                    )}

                    <h4 className="gen-doc-subheading">Cover letters</h4>
                    {!job.cover_letters?.length ? (
                      <p className="status muted">None for this job.</p>
                    ) : (
                      <ul className="gen-doc-nested-list">
                        {job.cover_letters.map((item) => (
                          <li key={item.uuid}>
                            <details className="gen-doc-details">
                              <summary className="gen-doc-summary">
                                Cover letter — {formatDocWhen(item.created_at) || item.uuid.slice(0, 8)}
                              </summary>
                              <div className="output gen-doc-preview">{item.content}</div>
                              <div className="item-actions">
                                <button
                                  type="button"
                                  className="btn-small btn-secondary"
                                  onClick={() => openEditGeneratedCoverLetter(item, job.snapshot)}
                                >
                                  Edit
                                </button>
                                <button
                                  type="button"
                                  className="btn-small btn-danger"
                                  onClick={() => deleteGeneratedCoverLetter(item.uuid)}
                                >
                                  Delete
                                </button>
                              </div>
                            </details>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </details>
              </li>
            ))}
          </ul>
        ) : null}

        {((applicationTree.ungrouped?.resumes?.length || 0) > 0 ||
          (applicationTree.ungrouped?.cover_letters?.length || 0) > 0) && (
          <div className="ungrouped-generated" style={{ marginTop: '1.25rem' }}>
            <h3 className="subsection-title">Earlier saves (not linked to a job record)</h3>
            <p className="section-desc">
              These were created before job-grouping was enabled, or if the job record was removed. You can still edit or delete them individually.
            </p>
            {applicationTree.ungrouped?.resumes?.length > 0 && (
              <>
                <h4 className="gen-doc-subheading">Resumes</h4>
                <ul className="gen-doc-nested-list">
                  {applicationTree.ungrouped.resumes.map((item) => (
                    <li key={item.uuid}>
                      <details className="gen-doc-details">
                        <summary className="gen-doc-summary">
                          Resume — {formatDocWhen(item.created_at)}
                        </summary>
                        <div className="output gen-doc-preview">{item.content}</div>
                        <div className="item-actions">
                          <button
                            type="button"
                            className="btn-small btn-secondary"
                            onClick={() => openEditGeneratedResume(item, item.job_posting)}
                          >
                            Edit
                          </button>
                          <button
                            type="button"
                            className="btn-small btn-danger"
                            onClick={() => deleteGeneratedResume(item.uuid)}
                          >
                            Delete
                          </button>
                        </div>
                      </details>
                    </li>
                  ))}
                </ul>
              </>
            )}
            {applicationTree.ungrouped?.cover_letters?.length > 0 && (
              <>
                <h4 className="gen-doc-subheading">Cover letters</h4>
                <ul className="gen-doc-nested-list">
                  {applicationTree.ungrouped.cover_letters.map((item) => (
                    <li key={item.uuid}>
                      <details className="gen-doc-details">
                        <summary className="gen-doc-summary">
                          Cover letter — {formatDocWhen(item.created_at)}
                        </summary>
                        <div className="output gen-doc-preview">{item.content}</div>
                        <div className="item-actions">
                          <button
                            type="button"
                            className="btn-small btn-secondary"
                            onClick={() => openEditGeneratedCoverLetter(item, item.job_posting)}
                          >
                            Edit
                          </button>
                          <button
                            type="button"
                            className="btn-small btn-danger"
                            onClick={() => deleteGeneratedCoverLetter(item.uuid)}
                          >
                            Delete
                          </button>
                        </div>
                      </details>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
        )}
      </section>

      {generatedDocEditor && (
        <div
          className="modal-backdrop"
          role="presentation"
          onClick={closeEditGenerated}
        >
          <div
            className="modal-panel"
            role="dialog"
            aria-modal="true"
            aria-labelledby="generated-editor-title"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="modal-header">
              <h3 id="generated-editor-title" className="modal-title">
                {generatedDocEditor.kind === 'resume'
                  ? 'Edit generated resume'
                  : 'Edit generated cover letter'}
              </h3>
              <button
                type="button"
                className="modal-close"
                onClick={closeEditGenerated}
                disabled={generatedDocEditorSaving}
                aria-label="Close"
              >
                ×
              </button>
            </div>
            {generatedDocEditor.jobPosting && (
              <p className="modal-context">
                <strong>Job context:</strong>{' '}
                <span className="modal-context-text">
                  {generatedDocEditor.jobPosting.replace(/\n+/g, ' ').slice(0, 280)}
                  {generatedDocEditor.jobPosting.length > 280 ? '…' : ''}
                </span>
              </p>
            )}
            <label className="modal-label" htmlFor="generated-editor-body">
              Content
            </label>
            <textarea
              id="generated-editor-body"
              ref={generatedEditorTextareaRef}
              className="modal-textarea"
              value={generatedDocEditor.draft}
              onChange={(e) =>
                setGeneratedDocEditor((prev) =>
                  prev ? { ...prev, draft: e.target.value } : prev
                )
              }
              spellCheck="true"
            />
            {generatedDocEditorError && (
              <p className="status error modal-error">{generatedDocEditorError}</p>
            )}
            <div className="modal-actions">
              <button
                type="button"
                className="btn btn-secondary"
                onClick={closeEditGenerated}
                disabled={generatedDocEditorSaving}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn"
                onClick={saveEditGenerated}
                disabled={generatedDocEditorSaving}
              >
                {generatedDocEditorSaving ? 'Saving…' : 'Save'}
              </button>
            </div>
            <p className="modal-hint">Press <kbd>Esc</kbd> to cancel.</p>
          </div>
        </div>
      )}
    </div>
  )
}
