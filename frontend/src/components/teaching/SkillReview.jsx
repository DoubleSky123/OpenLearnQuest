import { useEffect, useState } from 'react';
import { sourceName } from './presentation';
import { useTransport } from './transport';

// This optional view is intentionally outside the exercise and grading path. At the
// end of a plan a skill close to checked can be checked now (a short plan of its own).
// No skill is inferred from the session score, and unknown states stay hidden.
export default function SkillReview({ onChallenge }) {
  const { readProgress } = useTransport();
  const [skills, setSkills] = useState([]);
  useEffect(() => {
    const controller = new AbortController();
    readProgress(controller.signal).then(data => {
      if (controller.signal.aborted || !Array.isArray(data?.skills)) return;
      setSkills(data.skills.filter(s => s?.name && typeof s.says === 'string'
        && ['learning', 'provisional', 'verified', 'needs_check'].includes(s.status)));
    }).catch(() => {});
    return () => controller.abort();
  }, [readProgress]);
  if (!skills.length) return null;
  return (
    <section className="ta-review">
      <h2>Your skills across practice sessions</h2>
      {skills.map(skill =>
        <details key={skill.id}>
          <summary>{skill.name}{skill.status === 'verified' && ' · Verified'}</summary>
          <p>{skill.says}</p>
          {skill.checked_on && <p>Last verified · <span className="ta-day">{skill.checked_on}</span></p>}
          {skill.sources?.length > 0 && <>
            <h3>Independent work</h3>
            <ul>{skill.sources.map((source, i) => <li key={i}>{sourceName(source)}
              {source.on && <> · <span className="ta-day">{source.on}</span></>}</li>)}</ul>
          </>}
          {skill.still_needed?.length > 0 && <>
            <h3>Still to practise</h3>
            <ul>{skill.still_needed.map(text => <li key={text}>{text}</li>)}</ul>
          </>}
          {skill.later_check?.says && <p>{skill.later_check.says}</p>}
          {onChallenge && ['provisional', 'needs_check'].includes(skill.status) && skill.id?.startsWith('KC') &&
            <button className="ta-link" onClick={() => onChallenge(skill.id)}>Check it now, on my own</button>}
        </details>
      )}
    </section>
  );
}
