import React, { Component, Suspense, lazy, useState, useCallback, useEffect, useLayoutEffect, useRef } from 'react';
import { useAuth } from './contexts/AuthContext';
import { useEmotion } from './contexts/EmotionContext';
import { progressApi, emotionApi, authApi, studyApi } from './services/api';
import { EMOTIONS } from './services/adaptiveEngine';
import { endsBy, teachingStatus } from './services/teachingApi';
import { LEARNING_SCREENS, enter, forgetNav, leaveForMap, markScreen, readNav, restoreTo, stepTo } from './services/teachingNav';
import { screenOf } from './components/teaching/learningPath';

import AuthPage from './components/AuthPage';
import ModuleSelector from './components/ModuleSelector';
import ModuleWelcomePage from './components/ModuleWelcomePage';
import TutorialIntroPage from './components/TutorialIntroPage';
import ModeSelector from './components/ModeSelector';
import UnitPath from './components/UnitPath';
import DailyChallenge from './components/DailyChallenge';
import MistakeBook from './components/MistakeBook';
import Leaderboard from './components/Leaderboard';
import EmotionCheckIn from './components/EmotionCheckIn';
import AgenticSession from './components/AgenticSession';
import TeachSession from './components/TeachSession';
import AdaptiveLab from './components/AdaptiveLab';
import AdminDashboard from './components/AdminDashboard';
import StudyConsent from './components/StudyConsent';
import StudyTest from './components/StudyTest';
import ScreenBoundary from './components/shared/ScreenBoundary';
import ScreenLoading from './components/shared/ScreenLoading';
import { hasWebGL } from './city/webgl';

// Screens where the study step is re-checked (a test may have opened since):
// home and the menus, never in the middle of a question.
const STUDY_CHECK_SCREENS = new Set(['menu', 'school', 'path']);

// Home is the student's 3D city (three.js loads only here, after login).
const CityHome = lazy(() => import('./city/CityHome'));
// A unit's lesson with Mira (the Tutor Agent, TA6.5): loads only when a card opens one.
const LessonSession = lazy(() => import('./components/teaching/LessonSession'));
// Finding a starting point, and what it showed (TA6.6): opened from the learning map.
const PlacementSession = lazy(() => import('./components/teaching/PlacementSession'));
const LearningProfile = lazy(() => import('./components/teaching/LearningProfile'));

// If the city can't load (chunk or GL failure), home falls back to the module menu.
class CityBoundary extends Component {
  constructor(props) { super(props); this.state = { failed: false }; }
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch() { this.props.onFail(); }
  render() { return this.state.failed ? null : this.props.children; }
}

function CityLoading() {
  return (
    <div className="min-h-screen bg-sky-100 flex items-center justify-center">
      <div className="text-sky-900 text-lg font-medium">Loading your city…</div>
    </div>
  );
}

export default function App() {
  const { user, loading, logout, updateXP, patchUser } = useAuth();
  const { setEmotion } = useEmotion();

  const [screen,            setScreen]            = useState('menu');
  const [moduleId,          setModuleId]          = useState('singly');
  const [gameMode,          setGameMode]          = useState('stress-free');
  const [chosenOperation,   setChosenOperation]   = useState(null);
  const [lessonOperation,   setLessonOperation]   = useState(null);   // the unit card's operation (its lesson)
  const [cityOk,            setCityOk]            = useState(hasWebGL);
  const [mistakesBack,      setMistakesBack]      = useState('path');
  const [labAction,         setLabAction]         = useState(null);   // what the path card asked the lab to do first

  // The learning map and what opens from it (TA6.6, off unless the server says so): these
  // screens use the browser's history (services/teachingNav.js), the others never did.
  const [mapOn,             setMapOn]             = useState(false);  // the map is on, as last read
  const [opened,            setOpened]            = useState(null);   // the lesson or placement on screen: { view }, or { run } to read
  const [restoring,         setRestoring]         = useState(null);   // { entry, boot, to }: back to a screen of the history

  // The classroom study (off unless the server enables it): consent or a test
  // comes before playing. undefined = not checked yet, null = nothing to do.
  const [studyStep,         setStudyStep]         = useState(undefined);

  // Another login on this computer starts at home, never inside the last student's
  // lesson, game, unit or study step (a shared classroom computer: the screen used to
  // survive a log-out, and the next student opened the previous one's unit). Reset
  // while rendering, not in an effect: nothing of the old screen is drawn for the new user.
  const [navUser, setNavUser] = useState(user?.id ?? null);
  if ((user?.id ?? null) !== navUser) {
    setNavUser(user?.id ?? null);
    setScreen('menu');
    setModuleId('singly');
    setGameMode('stress-free');
    setChosenOperation(null);
    setLessonOperation(null);
    setLabAction(null);
    setStudyStep(undefined);
    setMapOn(false);
    setOpened(null);
    // a refresh on one of the map's screens: this learner's own entry, never another's
    const entry = readNav(window.history.state, user?.id);
    setRestoring(entry && { entry, boot: true });
  }
  const checkStudy = user && !user.is_admin && STUDY_CHECK_SCREENS.has(screen);
  useEffect(() => {
    if (!checkStudy) return undefined;
    let alive = true;
    studyApi.status()
      .then((r) => { if (alive) setStudyStep(r.step ?? null); })
      .catch(() => { if (alive) setStudyStep(null); });   // the server still refuses practice if a step is due
    return () => { alive = false; };
  }, [checkStudy, screen, user?.id]);

  // A refresh or the browser's Forward: the entry names the screen, the server says what is
  // still under way. Nothing is created. Without an answer, the map's own page says so.
  useEffect(() => {
    if (!restoring || restoring.to) return undefined;
    const controller = new AbortController();
    const found = (to) => { if (!controller.signal.aborted) setRestoring((r) => r && { ...r, to }); };
    teachingStatus(endsBy(controller.signal, 20000))
      .then((status) => found(restoreTo(restoring.entry, status)))
      .catch(() => found({ screen: 'path' }));
    return () => controller.abort();
  }, [restoring]);
  if (restoring?.to && (!restoring.boot || studyStep !== undefined)) {   // after a refresh the study's step comes first
    const { screen: to, run } = restoring.to;
    setRestoring(null);
    setMapOn(to !== 'home');
    setOpened(run ? { run } : null);
    setScreen(to === 'home' ? 'menu' : to);
  }

  const onLearningScreen = mapOn && moduleId === 'singly' && LEARNING_SCREENS.has(screen);
  const userId = user?.id ?? null;
  useEffect(() => {
    if (loading || restoring) return;
    if (userId === null || !onLearningScreen) forgetNav();
    else markScreen(userId, screen);
  }, [loading, restoring, userId, onLearningScreen, screen]);
  useLayoutEffect(() => {
    if (onLearningScreen) window.scrollTo(0, 0);
  }, [onLearningScreen, screen]);

  const leaving = useRef(null);           // the browser is on its way back to the map: one step, not two
  useEffect(() => {
    const onPop = (event) => {
      clearTimeout(leaving.current);
      leaving.current = null;
      const to = stepTo(readNav(event.state, userId), { restoring, on: onLearningScreen });
      if (to.forget) { forgetNav(); return; }                           // the other screens stay where they are
      setRestoring(to.restoring ?? null);
      if (to.screen) { setOpened(null); setScreen(to.screen); }
    };
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, [restoring, onLearningScreen, userId]);

  const toPath = () => {                  // Back from a lesson, a placement, the profile
    if (leaving.current) return;
    if (!leaveForMap(userId)) { setScreen('path'); return; }
    // should the browser have nowhere to go back to, the map comes all the same
    leaving.current = setTimeout(() => { leaving.current = null; setScreen('path'); }, 1000);
  };
  const showProfile = () => { enter(userId, 'profile'); setOpened(null); setScreen('profile'); };
  const showOpened = (view) => {          // a lesson or a placement is open: its page
    const to = screenOf(view);
    if (to === 'path') { toPath(); return; }
    enter(userId, to, view.lesson?.operation);
    setMapOn(true);
    setOpened({ view });
    setScreen(to);
  };
  const openLesson = useCallback((operation) => {
    setLessonOperation(operation);
    setOpened(null);
    setScreen('lesson');
  }, []);

  const openMistakes = (from) => { setMistakesBack(from); setScreen('mistake-book'); };

  const handleXpGained = useCallback(async (amount) => {
    try {
      const res = await progressApi.addXP(amount);
      updateXP(res.xp);
    } catch { /* best-effort */ }
  }, [updateXP]);

  // Onboarding persistence — stored in the user record (backend), not localStorage
  const isOnboardingDone = (mod) => mod === 'singly' ? !!user?.onboarding_singly_done : false;
  const markOnboardingDone = useCallback((mod) => {
    authApi.completeOnboarding(mod).catch(() => {}); // best-effort, UI state already updated
  }, []);

  const handlePostEmotion = (emotion) => {
    if (emotion) {
      setEmotion(emotion, 'self-report');
      emotionApi.logSelfReport({ emotion }).catch(() => {});
    }
    setScreen('path');
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-indigo-900 to-purple-900 flex items-center justify-center">
        <div className="text-white text-xl">Loading…</div>
      </div>
    );
  }

  if (!user) return <AuthPage />;
  if (user.is_admin) return <AdminDashboard onBack={logout} />;

  // ── The study's steps come before anything else ──────────────────────────────
  if (studyStep === undefined && STUDY_CHECK_SCREENS.has(screen)) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-indigo-900 to-purple-900 flex items-center justify-center">
        <div className="text-white text-xl">Loading…</div>
      </div>
    );
  }
  if (studyStep?.step === 'consent')
    return <StudyConsent consent={studyStep.consent} onDone={setStudyStep} onLogout={logout} />;
  if (studyStep?.step === 'test')
    return <StudyTest key={studyStep.kind} kind={studyStep.kind} onDone={setStudyStep} onLogout={logout} />;

  // Back to a screen of the history: the server is asked what is still there
  if (restoring) {
    return restoring.boot ? (
      <div className="min-h-screen bg-gradient-to-br from-indigo-900 to-purple-900 flex items-center justify-center">
        <div className="text-white text-xl">Loading…</div>
      </div>
    ) : <ScreenLoading />;
  }

  // ── Screens ──────────────────────────────────────────────────────────────────

  // Module welcome + beginner/experienced gate
  if (screen === 'module-welcome')
    return (
      <ModuleWelcomePage
        onBeginner={() => setScreen('tutorial-intro')}
        onExperienced={() => {
          patchUser({ onboarding_singly_done: true });
          markOnboardingDone(moduleId);
          setScreen('path');
        }}
        onBack={() => setScreen('school')}
      />
    );

  // Tutorial slides (beginner path — egg reveal is at the end of TutorialIntroPage)
  if (screen === 'tutorial-intro')
    return (
      <TutorialIntroPage
        xp={user.xp}
        onBack={() => setScreen('module-welcome')}
        onComplete={() => {
          patchUser({ onboarding_singly_done: true });
          markOnboardingDone(moduleId);
          setScreen('path');
        }}
      />
    );

  // Post-session emotion check-in
  if (screen === 'emotion-post')
    return (
      <EmotionCheckIn
        onConfirm={handlePostEmotion}
        onSkip={() => handlePostEmotion(null)}
      />
    );

  if (screen === 'mistake-book')
    return <MistakeBook onBack={() => setScreen(mistakesBack)} />;

  if (screen === 'leaderboard')
    return <Leaderboard onBack={() => setScreen('path')} />;

  if (screen === 'daily-challenge')
    return <DailyChallenge xp={user.xp} onBack={() => setScreen('path')} />;

  // Unit path (choose a unit + mode; the curriculum picks the operation)
  if (screen === 'path')
    return (
      <UnitPath
        moduleId={moduleId}
        xp={user.xp}
        onStart={(mode, operation) => {
          setGameMode(mode);
          setChosenOperation(operation);
          setScreen('session');
        }}
        onLesson={moduleId === 'singly' ? openLesson : undefined}
        learner={user.id}
        mapKnown={mapOn}
        onMap={setMapOn}
        onOpened={showOpened}
        onProfile={showProfile}
        onBack={() => setScreen('school')}
        onDailyChallenge={moduleId === 'singly' ? () => setScreen('daily-challenge') : undefined}
        onMistakeBook={() => openMistakes('path')}
        onLeaderboard={() => setScreen('leaderboard')}
        onTeach={moduleId === 'singly' ? () => setScreen('teach') : undefined}
        onLab={moduleId === 'singly' ? action => { setLabAction(action); setScreen('lab'); } : undefined}
      />
    );

  // The starting-point lab (shown on the path only when the server opens it)
  if (screen === 'lab')
    return <AdaptiveLab initialAction={labAction} onBack={() => setScreen('path')} />;

  // A unit's lesson with Mira (Stress-Free, while the server has the Tutor Agent open)
  if (screen === 'lesson')
    return (
      <ScreenBoundary key="lesson" onBack={toPath}>
        <Suspense fallback={<ScreenLoading />}>
          <LessonSession operation={lessonOperation} opened={opened?.view} run={opened?.run} xp={user.xp}
            onBack={toPath} onOpened={showOpened} />
        </Suspense>
      </ScreenBoundary>
    );

  // Finding a starting point, then the learning profile (both only from the learning map)
  if (screen === 'placement')
    return (
      <ScreenBoundary key="placement" onBack={toPath}>
        <Suspense fallback={<ScreenLoading />}>
          <PlacementSession opened={opened?.view} run={opened?.run} xp={user.xp} onMap={toPath} onProfile={showProfile}
            onLesson={showOpened} />
        </Suspense>
      </ScreenBoundary>
    );
  if (screen === 'profile')
    return (
      <ScreenBoundary key="profile" onBack={toPath}>
        <Suspense fallback={<ScreenLoading />}>
          <LearningProfile xp={user.xp} onMap={toPath} onOpened={showOpened} />
        </Suspense>
      </ScreenBoundary>
    );

  // Teach Quinn — the elective (shown on the path only when the server enables it)
  if (screen === 'teach')
    return <TeachSession onBack={() => setScreen('path')} />;

  // AI-driven game session
  if (screen === 'session')
    return (
      <AgenticSession
        moduleId={moduleId}
        xp={user.xp}
        mode={gameMode}
        operation={chosenOperation}
        onBack={() => setScreen('path')}
        onXpGained={handleXpGained}
        onComplete={() => setScreen('emotion-post')}
      />
    );

  // The school: the module menu, i.e. the original learning flow
  const school = (
    <ModuleSelector
      xp={user.xp}
      username={user.username}
      onSelect={(mod) => { setModuleId(mod); setScreen(isOnboardingDone(mod) ? 'path' : 'module-welcome'); }}
      onMistakeBook={() => openMistakes(cityOk ? 'school' : 'menu')}
      onLogout={logout}
      onBack={cityOk ? () => setScreen('menu') : undefined}
    />
  );
  if (screen === 'school' || !cityOk) return school;

  // Default: home, the student's city
  return (
    <CityBoundary onFail={() => setCityOk(false)}>
      <Suspense fallback={<CityLoading />}>
        <CityHome
          username={user.username}
          xp={user.xp}
          onEnterSchool={() => setScreen('school')}
          onMistakeBook={() => openMistakes('menu')}
          onLogout={logout}
          onFail={() => setCityOk(false)}
        />
      </Suspense>
    </CityBoundary>
  );
}
