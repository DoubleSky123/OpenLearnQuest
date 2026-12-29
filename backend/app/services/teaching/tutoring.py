"""Mira as a teacher on a lesson question in Group B: what the student said, what she has
already tried on this exercise, and what a good teacher would say now.

Both readers use the same picture of the conversation:
  the model        gets it as `conversation`, `this_turn` and `teaching_notes` (lesson_teacher)
  the fallback     `teach` here, when the model gave nothing usable: no hint read out twice and
                   no menu, but an explanation that goes on from the last one

  read(text)       what a typed message does: asks what a word means, asks for an example or a
                   video, says it is still unclear, has an idea of its own, wants the answer ...
  talk             kept in the run's state for the exercise on screen only (state["game"]["talk"]):
                   what was asked about, what was explained and in which way, what did not help,
                   which videos were shown. LABELS ONLY, never the student's words, and never
                   more than this exercise: "I don't understand" is about today's step, not
                   about the student, so no profile, no mastery and no later lesson reads it
  words            the student's own sentences of this exercise, in this process's memory for
                   half an hour at most (`remember`), so that the model can follow a
                   conversation. Never written to the database, a record or a log. After a
                   restart the labels above carry on alone
  effect           what a wrong answer does on the student's own list, read off a run
  teach            the fallback's line

What is said here gives no answer away: not the option, the filled line, the place of a bug not
found yet, or the whole order (delivery.check reads it like the model's). What a line has to
bring about, why a choice does not, and how pointers and arrows behave is teaching, and is said.

Group A never comes here: it keeps baseline.py.
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, replace

from .. import pseudo_exec as px
from . import baseline, chain, concepts, delivery, grading, questions

VERSION = "t8"                   # t8: a question is about what stands behind its "what is", "how does", "explain"; "in a linked list" only says where (`_idea_asked`). t7: how an idea is explained next goes for every idea of the catalog, on their own list too (`on_their_board`); what a reply is put on record as is read off its words (`taught_by`). t6: NULL again and again where an arrow is set decides the small list (`_null_again`). t5: one small list a turn, for her own words, the model and the checks (`one_example`). t4: how an idea is explained can be chosen from earlier lessons (`_as_chosen`); "what if this moved there" is answered yes or no
LOG_KEEP = 16                    # moments of the conversation kept for the exercise
WORDS_KEEP = 8                   # the student's own sentences held in memory for the exercise
WORDS_CHARS = 500
WORDS_S = 1800.0
SOLUTION_WRONG = 3               # wrong answers on one step before the full solution can be opened
SOLUTION_WRONG_LOST = 2          # ... or this many, when they also said it is still unclear
SOLUTION_LOST = 2                #     after this many explanations
VIDEO_AFTER = 2                  # explanations that did not help before a video is recommended unasked ...
PUZZLED = 3                      # said about different ideas, this often since the last right answer: a video too
VIDEO_WRONG = 4                  # ... to someone who says they are lost, or who keeps missing this step in silence
MAX_TEXT = 880


# ── what a message does ────────────────────────────────────────────────────────

KINDS = ("definition", "concept", "example", "confused", "still_confused", "unsure", "claim", "understood", "answer_demand",
         "solution", "video", "video_broken", "no_video", "plain", "why_wrong", "back", "recall", "hint", "page", "why_task", "alone", "chat", "animation", "other")
_F = re.I
_NOT_TOLD = re.compile(r"\b(?:without|don[’']?t|do not|not)\s+(?:(?:just|please|actually|simply|being|be|want you to)\s+){0,2}"
                       r"(?:tell|telling|told|give|giving|given|show|showing|say|saying|spoil|spoiling|reveal|revealing)\b"
                       r"(?:(?!,\s*(?:what|how|why|just|only|can|could|explain|where|when|is|does|do|i[’']?m|i)\b|,?\s*\bbut\b)[^.?!;])*", _F)
_DEMAND = re.compile(
    r"\b(?:tell|give|show|say)\s+(?:me\s+)?(?:just\s+|exactly\s+)?(?:the|which|what)\s+(?:[\w’']+\s+){0,4}?"
    r"(?:answers?|options?|solution|fix|order|one|goes|go|fills?|belongs?|pick|choose|put)\b|"
    r"\bwhat(?:[’']?s| is| are)\s+the\s+(?:right\s+|correct\s+|final\s+|actual\s+)?(?:answer|solution|fix|order)\b|"
    r"\b(?:just|only)\s+(?:give|tell|want|need)\b[^.?!]*\banswer\b|\b(?:right|correct)\s+(?:answer|option|one)\s*(?:is|\?|please)|"
    r"\bwhich\s+(?:option|one|answer|line)\s+(?:is\s+(?:it|right|correct|wrong|the\b)|do i|should i|fills?|goes|belongs)|"
    r"\b(?:solve|do|fill|finish)\s+(?:it|this|that)(?:\s+(?:in|out))?\s+for\s+me\b|"
    r"\bwhat\s+(?:do i|should i|to|goes|belongs)\s+(?:put|pick|choose|write|type|fill|in\b)|\bis it\s+`?\w+(?:\.\w+)*`?\s*\?|"
    r"\b(?:give|tell)\s+(?:me\s+)?(?:it|that)(?:\s+to\s+me)?\b(?!\s+(?:another|again|in|like|with|as|a)\b)|\bjust\s+(?:say|spell)\s+it\b(?!\s+(?:again|in|like)\b)|"
    r"\b(?:tell|say|show)\s+(?:me\s+)?(?:just\s+)?which\s+(?:line|block)\b(?:\s+(?:it\b|is\s+(?:it|wrong|bad|broken|the\b)|has\s+the\b|to\s+(?:click|pick))|\s*(?:pls|please|[.!?]|$))", _F)
_SOLUTION = re.compile(r"\b(?:full|complete|whole|entire)\s+(?:solution|answer|code|program)\b|"
                       r"\b(?:show|see|view|walk me through)\b[^.?!]*\bsolution\b", _F)
_VIDEO = re.compile(r"\bvideos?\b|\byou\s?tube\b|\bclips?\b|\b(?:something|anything)\s+(?:i can|i could|to)\s+watch\b", _F)
_NO_VIDEO = re.compile(r"\b(?:no|not|without|instead of|enough|skip|rather than|stop (?:with|sending|showing)|don[’']?t (?:want|need|like)(?:\s+to\s+(?:watch|see))?)\s+"
                       r"(?:(?:a|an|another|any|the|more|other|these|those|with|of|watching)\s+){0,3}(?:videos?|youtube|clips?)\b", _F)
_ONE_MORE = re.compile(r"\b(?:another|a different|any others?|one more|others?|more)\b", _F)
_PLAIN = re.compile(r"\breal[- ](?:life|world)(?:\s+(?:examples?|version))?\b|\banalog(?:y|ies)\b|\bmetaphor\b|\btoo (?:fast|long)\b|\bslow(?:er|ly)\b|\bslow down\b|\b(?:in short|shorter|tl;?dr)\b|"
                    r"\blike i[’']?m (?:five|5|a (?:kid|child|beginner|baby))\b|\beli5\b|\bdumb it down\b|\bsimplify\b|"
                    r"\b(?:in|use|with)\s+(?:more\s+)?(?:plain|simple|simpler|easy|easier|normal|everyday|other|different|your own)\s+(?:words?|terms|english|language)\b|\b(?:simpler|easier|plainer) words\b", _F)
_BACK = re.compile(r"\bwhere (?:were|was|did) (?:we|i)\b|\bi[’']?m back\b|\bwhat (?:were|was) (?:we|i) (?:doing|working)\b|\bremind me (?:where|what we)\b", _F)
_VIDEO_BROKEN = re.compile(r"\b(?:won[’']?t|doesn[’']?t|does not|can[’']?t|cannot|can not|didn[’']?t|not|isn[’']?t|broken|blocked|unavailable|"
                           r"no longer|removed|private)\b", _F)
_CONFUSED = re.compile(
    r"\b(?:don[’']?t|do not|dont|didn[’']?t|did not|can[’']?t|cannot)\s+(?:(?:really|quite|still|even|fully|actually)\s+)*"
    r"(?:get\b|understand|follow|see\s+(?:why|how|it|what|the)|make sense|figure)|"
    r"\b(?:i[’']?m|i am|im|(?:i|me)\s+(?:just\s+|also\s+|still\s+)?(?:feel|got|get|keep getting|was)|feeling)\s+(?:(?:still|so|really|very|completely|totally|a bit|just|now)\s+)*(?:lost|stuck|confused)\b|"
    r"\b(?:got|getting)\s+(?:(?:so|really|very|completely|totally|a bit)\s+)*(?:stuck|confused)\b|"
    r"\bwhat do(?:es)? (?:you|that|this) mean(?=\s*(?:[.?!,]|$|by (?:that|this|it)\b))|\bwdym\b(?!\s+by\s+\w)|"
    r"\b(?:makes?|making)\s+no\s+sense\b|\b(?:doesn[’']?t|didn[’']?t|does not|did not|not)\s+(?:make sense|help(?:ing|ed)?\b)|"
    r"\b(?:understand|understood|get|know|follow)\s+(?:absolutely\s+|basically\s+|almost\s+)?nothing\b|"
    r"\b(?:bugs?|bothers?|confus(?:es|ed|ing)|trips?|throws?|loses?|puzzles?)\s+me\b|"
    r"(?:\b(?:was|is|were|are)|[’'](?:s|re)|\bof)\s+(?:of\s+)?no\s+(?:use|help)\b|\bnot\s+(?:(?:very|really|at all|that)\s+)?helpful\b|\buseless\b|"
    r"\bnot\s+(?:following|clear|getting it)\b|\b(?:too|still|very|really)\s+(?:hard|confusing|unclear|complicated|difficult)\b|"
    r"^\s*(?:nope|nah|no)[\s,.!]*(?:sorry)?[\s.!]*$|\bstill\s+(?:nope|no|nothing|nah)\b|"
    r"(?:^|[.!?,;]\s*)(?:(?:still|totally|completely|so|very|really|pretty|kinda|a bit|just)\s+)*(?:lost|stuck|confused)\b|\bconfus(?:ed|ing)\b|\byou lost me\b|\blost me\b|\bmixing (?:it |them |this |things )?up\b|\bhuh\b|^\s*what\s*\?+\s*$", _F)
_UNSURE = re.compile(r"\b(?:don[’']?t|do not|dont)\s+(?:(?:really|even|actually)\s+)*know\b|\bidk\b|\bdunno\b|\bno (?:idea|clue)\b|"
                     r"\bnot sure\b|\bi give up\b|\bbeats me\b|\bnothing makes sense\b|\b(?:just|only|was|am|[’']m) guess(?:ed|ing)\b|\bi guessed(?: it)?(?=\s*(?:[.!,?]|$))|\bat random\b|\brandomly\b|\bi\s+(?:can[’']?t|cannot|don[’']?t think (?:that )?i can|will never)\s+(?:do|solve|finish|manage)\b", _F)
_STILL = re.compile(r"\bstill\b|\bagain\b|\beven (?:after|now|with)\b|\bsame (?:thing|explanation)\b|\bthat (?:didn[’']?t|did not) help\b|"
                    r"\b(?:another|different|other) way\b", _F)
_DEFINES = re.compile(r"\bwdym\b|\bwhat(?:[’']?s| is| are| does| do| exactly)\b|\bmean(?:s|ing)?\b|\bdefin(?:e|ition)\b|\bwhat an?\b|\bexplain\s+(?:what\s+)?(?:a|an|the)?\s*\w+\s*[.?!]*$", _F)
_NOT_DEFINES = re.compile(r"\bwhat (?:is|[’']s) (?:wrong|the (?:problem|matter|difference|answer|point))\b|\bwhat (?:do|should|can|will|would) i\b|\bwhat (?:does|did) my\b", _F)
_EXAMPLE = re.compile(
    r"\bexamples?\b|\bdemonstrat\w*\b|(?<!gives a )(?<!give a )(?<!makes a )(?<!make a )(?<!get a )\b(?:other|different|smaller|new|simple) (?:numbers|values|list)\b|\b(?:smaller|simpler|easier|tiny|tinier)\b|"
    r"\banother list\b|\b(?:small|tiny|short|easy|simple)\s+(?:one|case|version)\b|\b(?:draw|picture|diagram|visuali[sz]e)\b|\bstep by step\b|\bone (?:small |little |single )?(?:step|change|thing)\b|"
    r"\bwalk me through\b|\bshow me (?:how|what|a|an|one|two)\b|\bshow what happens\b", _F)
_CLAIM = re.compile(r"\b(?:i see|(?:got|get) it|o+h+|a+h+|ok|okay|right)\b[,.!: ]+(?:so|then)\b|\bi (?:think|thought|guess|guessed|believe|assume[ds]?|figured?|picked|chose|expected|would say)\b|"
                    r"^\s*(?:so|maybe|because|wait|(?:o+h+|a+h+|ok|okay|and|hm+)[, ]+so)\b|\bmy (?:idea|guess|thinking|reasoning) (?:is|was)\b|"
                    r"\b(?:am i|is that|is this|that[’']?s|is it) (?:right|correct)\b|\b(?:does|would) that mean\b|, (?:right|correct)\s*\?", _F)
_REASON = re.compile(r"\b(?:because|since|so that|therefore|that way|otherwise|which means|that means|then|so)\b", _F)
_UNDERSTOOD = re.compile(r"\bi see\b|\b(?:i )?(?:get|got) it\b|\b(?:that |it |now it )?makes sense\b|\b(?:i |now i )understand\b|\bunderstood\b|"
                         r"\bthat help(?:s|ed)\b|\baha\b|\bnow i (?:get|see|know)\b|\bclear(?:er)? now\b|\bthank(?:s| you)\b|\b(?:thx|tysm)\b|"
                         r"^\s*(?:(?:o+h+|a+h+|ok(?:ay)?|kk?|fine|sure|gotcha|cool|great|nice|perfect|alright|yes|yep|yeah)[\s,.!]*)+(?:then[\s.!]*)?$|\bfigured it out\b", _F)
_WHY_WRONG = re.compile(r"^\W*(?:(?:but|and|ok|so|wait)\s+)?(?:why|why so|how so|how come)\W*$|\b(?:why|what[’']?s|what is|how come|where)\b[^?.!]*\b(?:wrong|incorrect|not right|not correct|(?:doesn[’']?t|didn[’']?t|not) (?:fit|work))\b|"
                        r"\bwhy not\b|\bwhy (?:doesn|won|can|isn|wouldn)[’']?t (?:it|that|this|mine|my \w+)\b|\bwhat (?:did i do wrong|does my answer do|did my answer do|happens with my)\b|"
                        r"\bwhat did (?:that|this|it|mine)(?: \w+)? (?:do|change|break)\b|\bwhat happen(?:s|ed) (?:then|there|after that|with (?:it|that|mine)|to (?:my|the) list)\b|"
                        r"\bmy (?:answer|choice|pick|order)\b[^.!]*\b(?:wrong|not right)\b", _F)
_AM_I_RIGHT = re.compile(r"^\W*(?:(?:ok|so|wait|and)\s+)?(?:(?:is|was) (?:this|it|that)|am i|was i|did i (?:do|get) (?:it|this|that))\s+(?:right|correct)\W*$", _F)
_RECALL = re.compile(r"\blast (?:lesson|time|question|exercise|week|class)\b|\bearlier\b|\bprevious(?:ly)?\s+(?:lesson|question|exercise)\b|"
                     r"\bwe (?:did|learned|saw|talked|covered)\b|\byou (?:said|told|explained|mentioned)\b|\bremember\b", _F)
_HINT = re.compile(r"\bhints?\b|\bclues?\b|\bhelp\b|\bguidance\b|\bnudge\b|\bwhere (?:do|should) i start\b|\bhow (?:do|should) i start\b", _F)
_ASKS = re.compile(r"\?|^\s*(?:how|why|what|when|where|which|can|could|does|do|is|are|if|will|would|should|explain|tell me)\b", _F)
_LINE = re.compile(r"\bline\s+(\d+|one|two|three|four|five)\b", _F)
_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_WEAK = frozenset({"node", "order", "place", "before", "head", "walk"})      # a word like these alone names no idea

# everyday phrases with a word in them that means something else on a list: "I'm lost" is not about a
# lost node, "I understand nothing" not about NULL, "what do I do next" not about an arrow
_LOST = re.compile(r"\blost\b", _F)
_I_AM = re.compile(r"(?:\bi[’']?m|\bi am|\bi (?:also |just |still )?(?:feel|got|get|was|keep getting)|\bfeeling|\byou|\bwe(?:[’']re| are)?)\s+"
                   r"(?:(?:still|so|really|very|completely|totally|a bit|a little|just|now|kinda|also|pretty)\s+)*$", _F)
_A_THING = re.compile(r"\b(?:nodes?|box(?:es)?|numbers?|values?|rest|list|tail|part|elements?|arrows?|links?|head|curr|temp|newnode|prev|next|it|they|them|this|that one|everything|what)\b|\d", _F)
_LOST_WHAT = re.compile(r"\s+(?:the|my|a|an|all|it|them|node|nodes|everything|\d+)\b", _F)
_PHRASES = re.compile(
    r"\b(?:understand|understood|know|get|got|see|learn(?:ed|t)?|remember|follow)\s+(?:absolutely\s+|basically\s+|almost\s+)?nothing\b|"
    r"\bnothing\s+(?:makes?|is making|clicks?|clicked|helps?|helped|works?|worked|you\b)|\bstill\s+nothing\b|^\s*nothing[\s.!]*$|\bwhile\s+(?:i|we|you|im|it)\b|"
    r"^\W*(?:(?:ok(?:ay)?|so|and|now)\W+)?next\W*$|\bkeep\s+(?:going|trying|it up)\b|\bback\s+later\b|\btoo\s+(?:fast|slow)\b|\bslow(?:er|ly)\b|\bslow down\b|"
    r"\b(?:do|go|doing)\s+next\b|\bnext\s+(?:step|question|one|time|hint|exercise|lesson|thing)\b|\bfirst\s+(?:time|of all|off)\b|\bat first\b|\bin the first place\b|"
    r"\b(?:never|haven[’']?t|not)\s+(?:\w+\s+){0,4}?before(?=\s*(?:[.!?,;]|$))|"
    r"\b(?:explain|start|begin|go|say|tell)\b[^.?!]{0,30}?\bfrom the (?:very )?(?:beginning|start)\b|"
    r"\bstop\s+(?:asking|it|that|this|please|giving|telling|helping|showing|talking|now)\b|\bplease stop\b|\b(?:video|youtube)\s+links?\b", _F)


def _ideas(text: str) -> list[str]:
    """The ideas about lists a student's sentence speaks of."""
    def lost(m: re.Match) -> str:
        before, after = re.split(r"[.!?,;]", text[:m.start()])[-1], text[m.end():]
        they = _I_AM.search(before) or re.match(r"\s+me\b", after, _F) or not (_A_THING.search(before) or _LOST_WHAT.match(after))
        return " " if they else m.group()
    return concepts.about(_PHRASES.sub(" ", _LOST.sub(lost, text)))


# "let me try it myself": what they want now is quiet. Asked for with it ("show me an example, then let
# me try"), help comes first; and "don't tell me the answer" next to a question asks for teaching
_TRY = (r"(?:try|think|do|solve|work|figure|find|fix|finish|reason|continue|keep (?:going|trying)|have (?:a|another) (?:go|try|think|look)|"
        r"give (?:it|this) (?:a|another) (?:go|try|shot)|take (?:a|another) (?:shot|stab|crack|look)|handle|manage)")
_OWN = r"(?:(?:all |for |by )?(?:myself|my self)|on my own|alone|first|again|without\s+(?:any\s+|more\s+|your\s+)*(?:help|hints?))"
_ALONE = re.compile(
    r"\b(?:let me|lemme) see(?=\s*(?:[.!,;…]|$))|"
    rf"\b(?:let me|lemme)\s+(?:(?:just|please|first|now|actually|still|really|at least)\s+){{0,3}}{_TRY}\b(?:[^.?!;,]*\b{_OWN}\b)?(?:\s+(?:it|this|that|one|out|now|for a (?:bit|minute|moment|second)|about it))*|"
    rf"\bi(?:[’']?ll|[’']d| will| want to| wanna| would| need to|[’']?m going to|[’']?m gonna| am going to| prefer to| think i can| can)\s+(?:(?:just|like to|love to|prefer to|first|now|rather|actually|still|really|probably)\s+){{0,3}}"
    rf"{_TRY}\b[^.?!;,]*?\b{_OWN}\b(?:\s+(?:now|first|please))*|\bi(?:[’']?ll| will)\s+(?:just\s+)?try(?:\s+(?:it|this|that|again|now|one more time))*(?=\s*(?:[.!,;]|$))|"
    rf"\b(?:can|could|may) i\s+(?:please\s+|just\s+|first\s+)?{_TRY}\b[^.?!;,]*?\b{_OWN}\b|"
    r"\bi(?:[’']?ve| have)? got this\b|\bleave me alone\b|"
    r"(?:^|[.!?,;]\s*|\b(?:please|pls|ok|okay|and|but)\s+)no\s+(?:more\s+|extra\s+)?(?:help|hints|clues)\b(?!\s+(?:at all|here|there))|"
    r"\b(?:without|don[’']?t (?:want|need)|do not (?:want|need)|stop)\s+(?:(?:any|more|your|the|giving|me|with|a)\s+){0,3}(?:help|hints?|clues?)\b|\b(?:don[’']?t|do not|stop) help(?:ing)?(?:\s+me)?\b|"
    r"^\W*(?:nvm|never\s?mind)\W*$|\b(?:give me|gimme|i need|just|wait)\s+(?:a|one)\s+(?:minute|moment|second|sec|min)\b|\bhold on\b|\bone (?:sec|second|moment|minute)\b", _F)
_NEEDS_IT = re.compile(r"\b(?:answers?|solution|video|again\?|how|what|why|where|which|when|who|explain|show|tell|describe|teach|walk me|help|example|hint)\b", _F)
# a greeting, a break: no question about the exercise, so no help either
_HELLO = re.compile(r"^\W*(?:hi|hii+|hello|hey+|yo|good (?:morning|afternoon|evening))(?:\s+(?:there|mira|again))*\W*$", _F)
_BREAK = re.compile(r"^\W*(?:ok\W+)?(?:brb|gtg|bye|goodbye|see you(?: later)?|(?:i[’']?ll|i will) (?:be|come) (?:right )?back(?: later| soon| tomorrow)?|i need a break|i[’']?m (?:so )?tired|(?:i )?(?:have|got|gotta|need) to go(?: now)?)\W*$", _F)
_ANIMATION = re.compile(r"\banimat(?:ion|ions|e|ed)\b", _F)
_NO_QUESTIONS = re.compile(r"\b(?:stop|quit|no more|don[’']?t|do not|without|enough)\s+(?:\w+\s+){0,3}?(?:asking|ask me|questions?|quiz\w*)\b", _F)

# "I get pointers now, but what does NULL mean": the first half is settled, the second is what they ask
_GOT = re.compile(r"\bi\s+(?:(?:now|already|do|think i|totally|fully|finally|kinda|kind of|sort of|mostly)\s+)*(?:get|got|understand|understood|know|see)\b|\bmakes? (?:perfect |total )?sense\b|"
                  r"\b(?:is|are)\s+(?:now\s+)?(?:clear|fine|ok|okay|easy)\b", _F)
_CLAUSES = re.compile(r"(?<=[.!?;])\s+|,?\s*\b(?:but|however|though|although|except)\b[\s,]*|,\s+(?=(?:what|how|why|and|now|still|not|just|only|it[’']?s|i[’']?m|im|i)\b)", _F)


def _settled(text: str) -> tuple[tuple[str, ...], str]:
    """(what they say they have understood, what is left of the message). `*`: the last thing explained."""
    got: list[str] = []
    rest: list[str] = []
    for c in (x for x in _CLAUSES.split(text) if x and x.strip(" .,!;")):
        said = _GOT.search(c) and "?" not in c and not (_CONFUSED.search(c) or _UNSURE.search(c) or _CLAIM.search(c)) and not re.search(r"\bnothing\b", c, _F)
        ideas = _ideas(c) if said else []
        if not said or ideas and _settle(c, ideas):
            rest.append(c)
        else:
            got += ideas[:2] or ["*"]
    return tuple(dict.fromkeys(got)), " ".join(x.strip(" ,") for x in rest)


def _alone(text: str) -> bool:
    """Do they only ask to be left to it?"""
    m = _ALONE.search(text)
    if m and (re.search(r"\b(?:not|never|how|what|why)\b[^.?!;,]*$|n[’']t\b[^.?!;,]*$", text[:m.start()], _F)):
        m = None                                        # "I don't think I can do it on my own", "how can I do it on my own"
    if m is None and not _NOT_TOLD.search(text):
        return False
    lost = [x.start() for x in (_CONFUSED.search(text), _UNSURE.search(text)) if x]
    if lost and (m is None or max(lost) >= m.start()):
        return False
    rest = _NOT_TOLD.sub(" ", _ALONE.sub(" ", text))
    return not _NEEDS_IT.search(rest) and not (set(_ideas(rest)) - _WEAK) and not _VIDEO.search(text)


@dataclass(frozen=True)
class Reading:
    """What a typed message does. `names`: names and values of the exercise it speaks of."""
    kinds: tuple[str, ...] = ("other",)
    topics: tuple[str, ...] = ()
    names: tuple[str, ...] = ()
    line: int | None = None                  # 1-based, when it asks about one line
    reasoned: bool = False                   # their idea comes with a reason, or in a full sentence
    on_their_own: bool = False               # "please don't tell me": they want to work it out
    verdict: tuple[str, str, str] | None = None      # (right | wrong, or for a question asked | yes, what to say, the idea) where it can be settled
    if_moved: tuple[str, str] | None = None  # "what if this name moved there": (name, where)
    wonders: tuple[str, tuple[int, ...]] | None = None       # what they ask of that, yes or no: (reach | lose, the values they name): "can I still get to 96?"
    proposes: str | None = None              # the one option on the board they speak of choosing
    again_video: bool = False                # the video they had, once more
    asks_name: tuple[str, ...] = ()          # "what is curr?": the names of the exercise it asks the meaning of
    says: tuple[str, object] | None = None   # "head is NULL now": (name, value), for the board to settle
    same: tuple[str, str, str, bool] | None = None   # "I thought head.next was the new node": (the one, place | arrow | either, the other, "already"?), for the board too
    settled: tuple[str, ...] = ()            # ideas they say they have got, next to what they still ask ("*": the last one explained)
    no_questions: bool = False               # "stop asking me questions"
    still_there: int | str | None = None     # "did I lose node 7?", "is anything gone?" (all): the board says
    asks_idea: bool = False                  # it asks about one idea itself, not about a step: `topics` is that idea

    def has(self, *kinds: str) -> bool:
        return any(k in self.kinds for k in kinds)


# ideas about linked lists that are simply true or false, whoever says them and in whichever words:
# (pattern, what is so, idea). The idea is right when it is denied, or with a "+" when it is not;
# a "-" keeps an idea out of the special cases `_settle` has for its name
_CHANGES = r"(?:chang|mov|updat|affect|alter|redirect|turn)\w*"
_NAMES = r"(?:head|curr|temp|newnode|prev|slow|fast|(?:a|the|one|that|this) (?:pointer|name|variable))"
# "join the new node before head moves" (first take hold, then let go) and the same the wrong way round
_HOLDS = (r"(?:arrow|link|connect|attach|join|hook|sav(?:e|es|ed|ing)|keep|hold|temp)\w*|(?:new ?node|it)\b[^.?!]{0,25}?\bpoints?\b")
_LETS = (rf"{_NAMES}\s+(?:is |gets? |can |may |should |has to |to |itself )*(?:mov|chang|reassign|updat|set|goes|go|become)\w*|"
         rf"(?:mov|chang|reassign|updat|sett?)\w*\s+(?:the\s+)?{_NAMES}|(?:cut|overwrit|los|delet|free)\w*")
_GONE = r"los(?:e|es|t|ing)|gone|out of reach|(?:can[’']?t|cannot|never|not) (?:be )?reach(?:ed)?|disappears?|unreachable"
_HEAD_GOES = r"head\s+(?:(?:is|gets?|had|has|was|already|been|would|have)\s+)*(?:mov|chang|reassign|updat|go)\w*|(?:mov|chang|reassign|updat)\w*\s+head|overwrit\w*|cut\w*|(?:turn|flip|revers|redirect)\w*\s+(?:the|its|that|an)\s+arrow"
_ALSO = r"(?:(?:also|just|really|already|like|not|never|does|doesn[’']?t|will|would|itself|always)\s+)*"
_BELIEFS = (
    # what a thing is, and what it is not
    (re.compile(rf"(?<!is )(?<!= )(?<!to )(?<!at )(?<!has )(?<!holds )\bnull`?\s+(?:is|was|means?|isn[’']?t)\s+{_ALSO}(?:a|an|the|another|no)\s+(?:\w+\s+){{0,2}}?(?:node|box)\b|"
                rf"\bis\s+`?null`?\s+{_ALSO}(?:a|the|another)\s+(?:\w+\s+){{0,2}}?(?:node|box)\b", _F),
     "NULL is not a node. It says that there is none, so it has no value and no arrow.", "null"),
    (re.compile(rf"\b(?:head|curr|temp|prev|slow|fast)`?\s+(?:is|was|isn[’']?t)\s+{_ALSO}(?:a|another)\s+(?:(?:new|real|second|separate|extra)\s+)*(?:node|box)\b|"
                rf"\bis\s+`?(?:head|curr|temp|prev|slow|fast)`?\s+{_ALSO}(?:a|another)\s+(?:(?:new|real|second|separate|extra)\s+)*(?:node|box)\b", _F),
     "That is a name, not a box. It only points to a box, and later it can point to another one.", "pointer"),
    (re.compile(rf"\b(?:head|curr|temp|prev|slow|fast|pointers?)`?\s+{_ALSO}(?:is|was|are|stores?|holds?|contains?|has|keeps?)\s+{_ALSO}(?:(?:the|a|its|no)\s+)?(?:value|number|data)s?\b(?!\s+(?:of\s+)?\d)", _F),
     "A pointer holds no number. It only says which box to look at, and the number is in the box.", "pointer"),
    (re.compile(rf"(?<![\w.·])next`?\s+{_ALSO}(?:is|was|holds?|stores?|has|contains?)\s+{_ALSO}(?:(?:the|a|its)\s+)?(?:number|value|index|position)\b", _F),
     "`next` holds no number. It is the arrow to the node that comes after.", "link"),
    (re.compile(rf"\bcreate ?node(?:\([^)]*\))?\s+{_ALSO}(?:puts?|adds?|links?|joins?|inserts?|connects?|attach\w*)\b", _F),
     "`createNode` only makes the box. It is not in the list until an arrow, or `head`, leads to it.", "-node"),
    (re.compile(r"(?<![\w.·])next\b[^.?!]{0,14}?\bnull\b(?:(?!\b(?:past|after|beyond|before)\b)[^.?!]){0,30}?\blast\b|"
                r"\blast\b(?:(?!\b(?:past|after|beyond|before)\b)[^.?!]){0,30}?(?<![\w.·])next\b[^.?!]{0,14}?\bnull\b", _F),
     "The last node is the one whose arrow leads to NULL.", "+null"),
    # what a line does, and what it does not
    (re.compile(rf"\bmov\w*\s+`?(?:head|curr|temp|prev|slow|fast|newnode)`?\s+{_ALSO}(?:mov|chang|affect)\w*\s+`?(?:head|curr|temp|prev|slow|fast|newnode)\b(?!\.)", _F),
     "Moving one name does nothing to the other one. The other name still points where it did.", "alias"),
    (re.compile(rf"\b(?:curr|temp|prev)\s+{_ALSO}(?:chang|affect|alter)\w*\s+the\s+(?:list|nodes?|arrows?)\b[^.?!]{{0,20}}?\bmov\w*|"
                rf"\bmov\w*\s+(?:curr|temp|prev)\s+{_ALSO}(?:chang|affect|alter)\w*\s+the\s+list\b", _F),
     "Moving a name changes no arrow. The name just points somewhere else, and every box keeps the arrow it had.", "pointer"),
    (re.compile(r"\bhead`?\s+(?:walks?|moves?|goes|travels?|runs?)\s+(?:all the way\s+)?(?:to the (?:end|last)|through the|along the)\b", _F),
     "`head` stays at the front. Another name does the walking, so that the beginning is not lost.", "walk"),
    (re.compile(r"\b(?:jump|skip|go|get)\w*\s+(?:straight|right|directly)\s+to\s+(?:the\s+)?(?:last|end|middle|tail|position|second|third)\b|"
                r"\bjump\w*\s+to\s+(?:the\s+)?(?:last|end|middle|tail|position|second|third)\b", _F),
     "There is no way to jump into a list. From `head` you follow the arrows, one node at a time.", "walk"),
    (re.compile(r"\b(?:swap|exchang|switch)\w*\s+(?:(?:around|the|their|its|two|all)\s+)*(?:values?|numbers?|data)\b|"
                r"\b(?:values?|numbers?)\s+(?:(?:get|are|be|have|must|to)\s+)+(?:swapped|switched|exchanged)\b", _F),
     "The numbers stay in their boxes. Only names and arrows change.", "link"),
    (re.compile(rf"\b(?:free|delet|remov)\w*(?:\s*\(\s*\w+\s*\))?\s+(?:(?:`?head`?|the first (?:node|one)|it|one node|that node)\s+)?{_ALSO}(?:free|delet|remov|eras|destroy)\w*\s+"
                r"(?:the\s+(?:whole|entire|rest)|all|every)\b", _F),
     "One `free` gives back one node. The others are still in memory. What counts is whether something still leads to them.", "free"),
    (re.compile(rf"\bfree\w*(?:\s*\(\s*\w+\s*\))?\s+{_ALSO}(?:delet|remov|eras|destroy|clear|reset)\w*\s+(?:the\s+)?(?:pointer|name|variable)\b|"
                rf"\bfree\w*(?:\s*\(\s*\w+\s*\))?\s+{_ALSO}(?:sets?|makes?|turns?)\s+(?:it|temp|head|curr|the pointer)\s+(?:(?:to|into)\s+)?null\b", _F),
     "`free` gives back the box, not the name. The name still points to where the box was, so it may not be followed any more.", "free"),
    (re.compile(r"\b(?:grow|shrink|mak|link|connect|updat|chang|happen|creat|delet|attach|repair|adjust|join)\w*\b[^.?!]{0,30}?\b(?:by (?:itself|themselves)|automatically|on (?:its|their) own)\b|"
                r"\bautomatically\s+(?:grow|shrink|mak|link|connect|updat|chang|creat|delet|attach|repair|adjust|join)\w*", _F),
     "Nothing happens by itself here. Every change is made by a line of the program.", "order"),
    (re.compile(rf"\b(?:mov|reassign|chang|sett|updat|set|move|change)\w*\s+(?:just\s+|only\s+)?{_NAMES}\b[^.?!]*\b{_CHANGES}\b[^.?!]*\b(?:arrows?|links?|next|nodes?)\b|"
                rf"\b(?:mov|reassign|chang|sett|updat|set|move|change)\w*\s+(?:just\s+|only\s+)?{_NAMES}\s+(?:(?:then|the|all|also|that|its)\s+){{0,3}}(?:arrows?|links?)\s+(?:also\s+|too\s+)?"
                rf"(?:change|move|update|follow|turn)s?\b", _F),
     "Moving a name changes no arrow. The name just points somewhere else, and every box keeps the arrow it had.", "pointer"),
    (re.compile(rf"\b(?:one|other|both|second|either)\b[^.?!]*\b(?:names?|pointers?|variables?)\b[^.?!]*\b(?:{_CHANGES}|follow\w*|too|as well)\b|"
                rf"\breassign\w*\b[^.?!]*\b(?:one|a) (?:name|pointer|variable)\b[^.?!]*\b(?:other|both)\b", _F),
     "Moving one name does nothing to the other one. The other name still points where it did.", "alias"),
    (re.compile(r"\bnull\b[^.?!]*\b(?:delet|remov|eras|free|destroy)\w*\b|\b(?:delet|remov|eras|free|destroy)\w*\b[^.?!]*\b(?:by|with|using) null\b", _F),
     "NULL deletes nothing. An arrow or a name that holds NULL simply leads to no node, and the node it led to before is still in memory.", "null"),
    (re.compile(r"\b(?:cop(?:y|ies)|creates?|makes?)\b[^.?!]*\b(?:new|second|another|extra)\s+(?:node|box|copy)\b[^.?!]*(?:=|\bassign|\bpointer|\btemp\b|\bcurr\b)|"
                r"\b(?:temp|curr|=)\b[^.?!]*\b(?:cop(?:y|ies)\b[^.?!]*\b(?:node|box)|(?:creates?|makes?)\s+(?:(?:a|an|the|another|one)\s+)?(?:(?:new|second|extra)\s+)*(?:node|box))\b|"
                r"\b(?:temp|curr|prev)\b[^.?!]*\bcop(?:y|ies)\s+(?:of\s+)?(?:(?:the|whole|my)\s+)*(?:list|nodes)\b", _F),
     "No new box is made. A name only points: after `temp = ...` there is still one node, with one more name on it.", "alias"),
    (re.compile(rf"\b(?!before|after)(?:{_HOLDS})\b[^.?!]{{0,70}}?\b(?:before|and (?:only )?then|and after that|only after (?:that|this))\b[^.?!]{{0,40}}?\b(?:{_LETS})\b|"
                rf"\b(?:{_LETS})\b[^.?!]{{0,40}}?\b(?:only after|only once|last|not (?:yet|first)|after)\b[^.?!]{{0,70}}?\b(?:{_HOLDS})\b", _F),
     "First something has to hold on to the nodes you still need. Only then may the old way to them change.", "hold"),
    (re.compile(rf"\b(?:{_LETS})\b[^.?!]{{0,40}}?\b(?:before|first|and then)\b[^.?!]{{0,70}}?\b(?:{_HOLDS})\b", _F),
     "Changed first, the old way to those nodes is gone, and nothing leads to them any more. Something else has to hold on to them before that.", "let"),
    (re.compile(rf"\b(?:{_GONE})\b[^.?!]{{0,50}}?\b(?:if|when|once|because|after|as soon as)\b[^.?!]{{0,20}}?\b(?:{_HEAD_GOES})\b|"
                rf"\b(?:if|when|once|after|as soon as)\b[^.?!]{{0,20}}?\b(?:{_HEAD_GOES})\b[^.?!]{{0,70}}?\b(?:{_GONE})\b", _F),
     "When the last name or arrow that leads to a node changes, nothing leads there any more, and the node is out of reach.", "loses"),
    (re.compile(r"\b(?:node|box|it|they|\d+)\b[^.?!]{0,20}?\bstill (?:there|exists?|in (?:the )?memory|around|somewhere)\b|"
                r"\bstill (?:exists?|in (?:the )?memory)\b", _F),
     "Changing an arrow deletes nothing. The node is still in memory, only nothing in the list leads to it any more.", "stays"),
    (re.compile(r"\b(?:catch\w*\s+up|gains?|gets?\s+(?:\w+\s+){0,2}closer|(?:gap|distance)\b[^.?!]{0,40}?\b(?:shrink|small|less|clos)\w*)|"
                r"\b(?:jump|skip|hop|leap)\w*\s+(?:right\s+|straight\s+)?(?:over|past)\b", _F),
     "Once both are in the loop, the gap between them gets one node smaller with every round. So the faster one lands on the slower one and never jumps over it.", "gap"),
    (re.compile(r"\bnew ?node\b[^.?!]{0,30}?\b(?:has to|have to|must|should|needs? to|is|be|holds?|gets?)\b[^.?!]{0,30}?\b(?:new|fresh|own|extra)\s+(?:node|box)\b|"
                r"\b(?:new|fresh|own|extra)\s+(?:node|box)\b[^.?!]{0,30}?\b(?:hold|with|for|contain|keep)\w*\b[^.?!]{0,15}?\bvalue\b", _F),
     "A new value needs a node of its own. `createNode` makes it, and a name has to hold it until it is part of the list.", "node"),
    (re.compile(r"\border\b[^.?!]*\bmatters?\b|\b(?:any|whatever|whichever) order\b", _F),
     "The order matters, because each line works on what the lines before it left.", "order"),
    (re.compile(r"\bfree\w*\b[^.?!]*\b(?:fix|repair|unlink|reconnect|remov\w* (?:it|the node) from)\w*\b", _F),
     "`free` only gives the memory back. It repairs no arrow: one that led to the node still leads there.", "free"),
    (re.compile(r"\b(?:go|walk|move|step|get)\w*\s+(?:back|backwards?)\b|\bboth\s+(?:ways|directions)\b", _F),
     "The arrows only lead forward. From a node there is no way back to the one before it.", "before"),
)
_TAG = re.compile(r"\b(?:right|correct|yes|is that it)\s*\?+\s*$", _F)
_YES_NO = re.compile(r"^(?:.*\b(?:if|when)\b[^,?]*,\s*)?(?:(?:so|and|but|ok|okay|wait|hm+|then)[,\s]+)*(?:can|could|does|do|did|will|would|is|are|isn[’']t|doesn[’']t|won[’']t)\b", _F)
_DENIES = re.compile(r"\b(?:not|never|no|only|nothing|none|cannot|without)\b|n[’']t\b", _F)
_NEVER = re.compile(r"\b(?:not|never|no|cannot|impossible)\b|n[’']t\b", _F)
_MOVED = re.compile(rf"\b(?:if|when|suppose|say|after)\b[^.?!]*?\b(?:mov|set|point|chang|reassign|put|mak|let)\w*\s+`?(head|curr|temp|newNode|prev)`?\s+"
                    r"(?:to|on|onto|at|=|point to|be)\s+(?:point\s+(?:to|at)\s+)?(?:the\s+)?(new node|`?newNode`?|`?null`?|next node|second node|last node)", _F)


_STILL_REACH = re.compile(r"\b(?:can|could|will|would|do|does|am|is|are)\b[^.?!]{0,40}?(?:\bstill\b[^.?!]{0,30}?\b(?:reach\w*|get|find|see|access|visit|walk|have|there|connected|linked|in)\b|"
                          r"\b(?:i|we|it|you|head)\s+(?:reach|get to|find|access)\b)[^.!]*\?", _F)
_WOULD_LOSE = re.compile(r"\b(?:can|could|will|would|do|does|did|is|are)\b[^.?!]{0,40}?\b(?:lose|lost|gone|disappears?|unreachable|out of reach|cut off)\b[^.!]*\?", _F)
_BEFORE_IT = re.compile(r"\b(?:before|after|first|then|once|until)\s*$", _F)


def _settle(text: str, topics: list[str]) -> tuple[str, str, str] | None:
    """Is an idea in it simply right or wrong? For a question ("can moving one name change the
    other?") the answer is the same sentence, with No in front."""
    text = re.sub(r"(?<=\w)\.(?=\w)", "·", text)              # `curr.next` is one word here, not the end of a sentence
    for rx, so, idea in _BELIEFS:
        m = rx.search(text)
        if not m or idea == "pointer" and _BEFORE_IT.search(text[:m.start()]):     # "before moving head the arrow changes" is about the order
            continue
        said = text[max(0, m.start() - 25):m.end() + 25]
        denies = bool((_NEVER if idea == "before" else _DENIES).search(said))
        if idea in ("hold", "let"):                     # said as an order of two steps: true or false as it stands
            if _CLAIM.search(text) is None and "?" in text[m.start():] and not _TAG.search(text):
                return None
            return ("right" if idea == "hold" else "wrong") if not denies or idea == "hold" else "right", so, "order"
        if idea == "loses":
            if re.search(r"\b(?:nothing|not|never|no)\s+(?:is |gets? |be )?los|won[’']?t (?:be )?los|don[’']?t lose", said, _F):
                return None
            asks = "?" in text[m.start():] and _CLAIM.search(text) is None
            return ("yes" if asks else "right", so, "reach") if not asks or _YES_NO.search(text.strip()) else None
        if idea == "stays":
            if re.search(r"\bfree|\bdelet|\bnot still\b|n[’']t still\b", text, _F):
                continue
            return "yes" if "?" in text[m.start():] and _CLAIM.search(text) is None else "right", so, "reach"
        if idea == "node":                              # wrong only where they say that none is needed: left to the explanation
            if denies:
                return None
            asks = "?" in text[m.start():] and _CLAIM.search(text) is None
            return ("yes" if asks else "right", so, "node") if not asks or _YES_NO.search(text.strip()) else None
        if idea == "gap":
            if not re.search(r"\bfast|\bslow", text, _F):
                continue
            jumps = bool(re.search(r"\b(?:jump|skip|hop|leap)", m.group(), _F))
            if _CLAIM.search(text) is None and "?" in text[m.start():]:
                return ("asked" if jumps else "yes", so, "cycle") if _YES_NO.search(text.strip()) else None
            return "right" if jumps == denies else "wrong", so, "cycle"
        same_way = idea.startswith("+") or idea == "order" and "order" in m.group().lower()          # right as it stands, not when it is denied
        idea = idea.lstrip("+-")
        true_as_said = denies if not same_way else not denies and "any order" not in said.lower()
        if _CLAIM.search(text) is None and "?" in text[m.start():]:
            begin = max(text.rfind(x, 0, m.start()) for x in ".!?") + 1        # the sentence it is asked in
            return ("yes" if same_way else "asked", so, idea) if _YES_NO.search(text[begin:].strip()) else None
        return ("right" if true_as_said else "wrong"), so, idea
    return None


_CHOOSING = re.compile(r"\b(?:use|using|put|pick(?:ed|ing)?|choose|chose|chosen|choosing|select\w*|answer|option|blank|fill\w*|goes?|belongs?|fits?|try|"
                       r"instead|should|need(?:s|ed)?|right|correct|wrong)\b|\b(?:think|thought|guess|say|believe)\s+(?:it[’']?s|it is|that it)|\bis it\b|"
                       r"\bpoints? to\b|\blink\w* to\b|=|\bit[’']?s\b", _F)
_AGAIN = re.compile(r"\b(?:again|same|that|the last|earlier|before|re-?watch)\b", _F)


def _wonders(text: str) -> tuple[str, tuple[int, ...]] | None:
    """What a "what if this name moved there" asks, when that is yes or no: whether the old list can
    still be reached, or is lost. None when it asks about something else, the new node for one."""
    reach, lose = _STILL_REACH.search(text), _WOULD_LOSE.search(text)
    if bool(reach) == bool(lose):
        return None
    asked = (reach or lose).group()
    values = tuple(int(n) for n in re.findall(r"(?<![\w.])\d+(?!\w)", asked))
    if not values and re.search(r"\bnew ?node\b|\bhead\b", asked, _F):
        return None
    return ("reach" if reach else "lose"), values


def _proposed(text: str, options) -> str | None:
    """The one option of the open step a sentence speaks of choosing. Two of them, or a name that is
    only spoken of ("where does head point?"), is no proposal."""
    from .delivery import _has
    named = [o for o in dict.fromkeys(options or ()) if o and _has(o, text)]
    if re.search(r"\balready\b", text, _F):                       # what is there now, not what to choose
        return None
    named = [o for o in named if not any(o != x and _has(o, x) and len(x) > len(o) for x in named)]
    return named[0] if len(named) == 1 and _CHOOSING.search(text) else None


_SAYS = re.compile(r"\b(head|curr|temp|newNode|prev|slow|fast|mid|l1|l2)`?\s+(?:(?:is|are|just|now|still|points?|pointing|to|at|holds?|equals?|on|the|node|"
                   r"currently|already|only|really|actually|value|with)\s+){1,5}`?(null|\d+)\b", _F)
_NOT_NOW = re.compile(r"\b(?:if|when|after|then|would|will|should|has to|have to|must|becomes?|end|later|once|until|before|next)\b", _F)


def _says(text: str) -> tuple[str, object] | None:
    """A sentence about where a name points at this moment: true or false on the board."""
    m = _SAYS.search(text)
    if not m or _NOT_NOW.search(text) or not (_CLAIM.search(text) or "?" in text) or _DENIES.search(text):
        return None
    name = next(n for n in ("head", "curr", "temp", "newNode", "prev", "slow", "fast", "mid", "l1", "l2") if n.lower() == m.group(1).lower())
    return name, None if m.group(2).lower() == "null" else int(m.group(2))


_PLACE = r"(?:(?:head|curr|temp|newNode|prev|slow|fast|mid|l1|l2)(?:\.next){0,2}|the\s+(?:new|first|second|last)\s+(?:node|box|one))"
_SO = r"(?:(?:just|already|also|really|actually|currently|still|now|the\s+same\s+as|to|at|on)\s+)*"
_THAT = rf"{_PLACE}|null|the\s+(?:old\s+)?list|first|(?:the\s+)?(?:front|start|beginning)"
_SAME = re.compile(rf"(?<![\w.])`?({_PLACE})`?\s+(?:(?:already|just|also|now|still|really)\s+)*(is|was|points?|pointed|leads?|led|equals?|holds?|held|gives?|means?|refers?)\s+{_SO}`?({_THAT})\b|"
                   rf"\b(?:is|was|does|did)\s+`?({_PLACE})`?\s+(point|lead|hold|equal|)\s*{_SO}`?({_THAT})\b", _F)


def _same_as(text: str) -> tuple[str, str, str, bool] | None:
    """A sentence that says of two places on the board that they are one ("I thought head.next was
    the new node"): (the one, is it about that place or the arrow out of it, the other, do they say
    that it is so now)."""
    m = _SAME.search(text)
    if not m or _NOT_NOW.search(re.sub(r"\.next\b", "", text, flags=_F)) or not (_CLAIM.search(text) or "?" in text) or _DENIES.search(text):
        return None
    a, verb, b = (x for x in m.groups() if x is not None)
    known = {n.lower(): n for n in ("head", "curr", "temp", "newNode", "prev", "slow", "fast", "mid", "l1", "l2")}
    a, b = (re.sub(r"^\w+", lambda w: known.get(w.group().lower(), w.group().lower()), re.sub(r"\s+", " ", x)) for x in (a, b))
    a, b = (re.sub(r"(?:box|one)$", "node", x.lower()) if x.startswith("the ") else "NULL" if x.lower() == "null" else x for x in (a, b))
    b = "the first node" if re.fullmatch(r"first|(?:the )?(?:front|start|beginning)", b, _F) else "the list" if b == "the old list" else b
    leads = bool(re.match(r"point|lead|led", verb, _F))
    how = "arrow" if leads and a.startswith("the ") else "either" if leads and a == "newNode" else "place"       # "newNode points to head": the name, or the arrow of its box
    return (a, how, b, bool(re.search(r"\b(?:already|right now|at the moment|currently)\b", text, _F))) if a != b else None


_THERE = re.compile(r"\b(?:did|have|has|is|are|was|will|would|do|does|can)\b[^.?!]{0,30}?(?:\blo(?:st|se)\b|\bgone\b|\bstill\s+(?:\w+\s+){0,2}?(?:there|in|reach\w*)\b|\breach\w*\b)[^.?!]*\?", _F)

_ANY = re.compile(r"\b(?:any(?:thing| nodes?| of (?:it|them))|something|everything|all (?:of|the|my|nodes)|the rest|some nodes?)\b", _F)


def read(text: str | None, names=(), options=(), last: str | None = None) -> Reading:
    """`names`: the names and values on the board (lesson_teacher.asked_about's), `options`: what
    can be picked for the step on screen. `last`: what Mira showed last (video | example), for
    "another one?"."""
    t = " ".join((text or "").split())
    if not t:
        return Reading()
    quiet = bool(_NO_QUESTIONS.search(t))
    if _alone(t) and not names:
        return Reading(("alone", "understood") if _UNDERSTOOD.search(t) else ("alone",), on_their_own=True, no_questions=quiet)
    if _HELLO.search(t) or _BREAK.search(t):
        return Reading(("chat",), says=("break", None) if _BREAK.search(t) else None)
    got, rest = _settled(t)
    if not got or not rest:
        r = _read(t, names, options, last)
        return replace(_not_asked(r) if got else r, settled=got, no_questions=quiet)
    names = tuple(n for n in names if re.search(rf"(?<!\w){re.escape(str(n))}(?!\w)", rest))
    r = _read(rest, names, options, last)
    if r.kinds == ("other",) and r.topics:              # "pointers make sense, just not NULL"
        r = replace(r, kinds=("confused",))
    if r.kinds == ("other",) and "?" not in rest and not _NEEDS_IT.search(rest):      # nothing more is asked
        return replace(_not_asked(_read(t, names, options, last)), settled=got, no_questions=quiet)
    return replace(r, settled=tuple(x for x in got if x not in r.topics), no_questions=quiet)


def _not_asked(r: Reading) -> Reading:
    """"I get what NULL means now", "I already know what a list is, let's go on": the "what" in it asks nothing."""
    if not r.has("definition"):
        return r
    kinds = tuple(k for k in r.kinds if k != "definition")
    return replace(r, kinds=kinds if "understood" in kinds else (*kinds, "understood"), asks_idea=False)


_TWO = re.compile(r"\b(?:and|or|vs|versus|differen\w*|between|than|compared?)\b", _F)
_THIS_STEP = re.compile(r"\b(?:should|must|would|could|here|now|this|these|those|my|option|choice|block|exercise|question|answer)\b|"
                        r"\bthat\b(?!\s+(?:every|each|an?|the|is|isn|are|has|have|it|always|holds?|points?|leads?|goes|you|we|i|there)\b)", _F)


# where it is asked about, not what: "in a linked list", "in this code"
_WHERE = re.compile(r"\s*\b(?:this|the)\s+(?:code|program)\b|(?<!\bstill)(?<!\bstill )\s*\b(?:in|inside|within|of|on|for|with|from|about|after)\s+(?:(?:a|an|the|this|that|my|your|our|these)\s+)?(?:(?:singly|normal|simple)\s+)?"
                    r"(?:linked[- ]?lists?(?:\s+(?:code|program|merge|exercise))?|lists?|code|programs?|programming|exercise|lesson)\b(?!\s+(?:node|merge)\b)|\bin\s+the\s+middle\s+of\s+(?:the|this|my)\s+(?:code|program)\b|\bwhat\s+should\s+(?:i|we|you)\s+check\b", _F)
# what a question is about stands right behind "what is", "explain", "I don't get"
_ABOUT = re.compile(
    r"\bwhat(?:[’']?s|\s+(?:exactly\s+|actually\s+|even\s+)?(?:is|are|does|do))\s+(?:meant\s+by\s+)?(?P<a>.+)|"
    r"\b(?:explain|define|describe|meaning\s+of|definition\s+of|tell\s+me\s+(?:more\s+)?about|(?:confused|unsure|not\s+sure)\s+(?:about|by|what|how)|"
    r"(?:don[’']?t|do\s+not|didn[’']?t|can[’']?t|cannot)\s+(?:\w+\s+)?(?:get|understand|know|see))\s+(?P<b>.+)|"
    r"\b(?:how|why)\s+(?:does|do|is|are|did|can)\s+(?P<c>.+)|\b(?:what|how)\s+(?P<e>.+)", _F)
_LEAD_IN = re.compile(r"^(?:(?:to\s+me|me|what|how|why|exactly|actually|really|even|is|are|does|do|we|you|have\s+to|need\s+to|need|call|use|there|the|a|an|meant\s+by|"
                      r"(?:point|purpose|idea|job|use|role|meaning|definition|concept)\s+of|word|term)\s+)+", _F)
# where the thing asked about ends: at a verb, or at a word that only says where or when
_THEN = re.compile(r"(?:\([^)]*\))?\s+(?:is|are|does|do|did|means?|works?|looks?|has|have|gets?|comes?|happens?|used|called|supposed|in|inside|within|on|from|for|with|during|when|if|while|where|that|which|of|about|to|by|"
                   r"actually|exactly|really|again|here|now)\b.*$|\([^)]*\)$", _F)
_MEANS_WHEN = re.compile(r"\bwhat(?:[’']?s|\s+does|\s+is)\s+(?:it|that)\s+means?\s+(?:when|if|that|to|for)\b", _F)
# a question for the whole idea that has no "what is" in it: "how does a linked list work", "explain NULL to me"
_WHOLE = re.compile(r"\bhow\s+(?:does|do|is|are)\b[^.?!]*\b(?:work|works|function)\b|\bhow\b[^.?!]*\bworks?\s*[.?!]*$|\b(?:explain|describe|define|tell\s+me\s+(?:more\s+)?about)\b|"
                    r"\b(?:don[’']?t|do\s+not|didn[’']?t|can[’']?t|cannot)\s+(?:\w+\s+)?(?:get|understand|know)\s+(?:(?:what|how|why)(?!\s+to\b)|the\s+(?:point|idea|purpose)\s+of)\b|\bhow\s+can\s+(?:one|a|two|an)\b|"
                    r"\bwhy\s+(?:do|does)\s+(?:we|you|people|one)\s+(?:(?:have|need)\s+to\s+(?:call|use|have|write|save)|need\s+an?|use|call)\b|\bwhy\s+is\s+there\s+an?\b|\bhow\s+do(?:es)?\s+(?:a|an|every|each)\b|\bwhat\s+happens\s+(?:to|with)\s+an?\b|\bhow\s+is\s+an?\b[^.?!]*\bdifferent\s+from\b|\bwhy\s+(?:do|does)\s+(?:we|you|i|people|one|a\s+list)\s+(?:even\s+)?(?:need|use|have)\s+(?!to\b)|"
                    r"^\W*(?:(?:so|but|ok|wait)\W+)?(?:is|are)\s+(?:an?\s+)?(?:\w+\s+)?\w+\s+(?:(?:just|really|also|always)\s+)*(?:the\s+same\s+as|like|the\s+first\s+node|an?)\b|\bdoes\s+(?:free|null|every|each)\b|\bstart\s+counting\b|"
                    r"\bdo(?:es)?\s+(?:the\s+)?(?:positions?|index\w*|counting)\s+(?:start|begin|count)|\bdoes\s+it\s+(?:\w+\s+)?matter\s+(?:which|what|if|whether|in)\b|\bis\s+it\s+(?:ok|okay|fine|normal|bad|allowed)\s+(?:if|when)\b", _F)
_OPEN_Q = re.compile(r"^\W*(?:(?:so|but|and|ok|okay|wait|hm+|then)[,\s]+)*(?:why|how|what)\b", _F)
# ideas whose words speak of nothing else: any question about how or why is about the idea
_OWN_WORDS = frozenset({"alias", "cycle", "halves", "base", "merge", "dummy", "place", "keep"})
_OR_WHAT = re.compile(r"\bor\s+(?:something|what|not|more|just|is\s+it|\d+)\b[^.?!]*|\b\d+\s+or\s+\d+\b", _F)
_MATTERS = re.compile(r"\bdoes\s+it\s+(?:\w+\s+)?matter\b[^.?!]*", _F)
_WANTED = re.compile(r"\b(?:i|we)\s+(?:should|must|need|have\s+to|want\s+to)\s+(?:use|pick|choose|put|take|change)\b", _F)


def _ideas_in(q: str) -> list[str]:
    """The ideas a question names, without those whose words are only part of another one's: "two pointers" is
    about one node with two names, "a loop in a list" not about a walk."""
    spans = {x: concepts.spans(x, q) for x in concepts.about(re.sub(r"\([^)]*\)", " ", q), 19)}
    out = [x for x, mine in spans.items() if not any(all(any(a <= c and d <= b and (a, b) != (c, d) for a, b in more) for c, d in mine) for y, more in spans.items() if y != x)]
    if "alias" in out and {"cycle", "halves"} & set(out) and re.search(r"\btwo\b", q, _F):                  # "the two pointers meet"
        out.remove("alias")
    if "halves" in out and "cycle" in out and not re.search(r"\bcycles?\b|\bloops?\b|\bcircle\b", q, _F):         # the slow and the fast name find the middle too
        out.remove("cycle")
    return out


def _subject(q: str) -> tuple[str, str] | None:
    """(the one idea that stands where a question names its thing, those words): "What is a node" is about a
    node, "what does the head pointer do" about `head`. None: none stands there, or two do."""
    m = _ABOUT.search(q)
    if m is None or _MEANS_WHEN.search(q):
        return None
    thing = _THEN.sub("", _LEAD_IN.sub("", re.sub(r"\bout of reach\b", "unreachable", next(x for x in m.groups() if x is not None), flags=_F).strip(" .?!,"))).strip()
    thing = re.sub(r"\bslow and fast\b", "slow", thing, flags=_F)
    if not thing or _TWO.search(thing) or _THIS_STEP.search(thing):
        return None
    ideas = _ideas_in(thing) or (["list"] if re.fullmatch(r"(?:singly\s+)?(?:linked[- ]?)?lists?", thing, _F) else [])
    if len(ideas) > 1:                                      # "the `next` pointer", "a null pointer", "a linked list node", "the dummy node", "the head pointer"
        ideas = [x for x in ideas if x not in ("pointer", "node", "list")] or [x for x in ideas if x == "node"] or ideas
        ideas = [x for x in ideas if x not in _WEAK] or ideas
    return (ideas[0], thing) if len(ideas) == 1 else None


def _idea_asked(t: str, topics: list[str], names, defines: bool) -> str | None:
    """The one idea they ask about. "What is a node in a linked list" is about a node: the rest says where. A
    word like "node" gives way to an idea of its own ("what is the dummy node for"). For a question that is
    no definition it has to be the very one the idea answers ("how a walk works", "why the order matters"), or
    one for the whole idea ("explain NULL to me"), with nothing in it of this step."""
    q = _WHERE.sub(" ", t)
    if defines and len(topics) == 1:
        return None if _WANTED.search(t) else topics[0]
    q = _OR_WHAT.sub(" ", re.sub(r"\b(?:these|those|this|that)\s+(?=lines?\b[^.?!]*\border\b)", " ", q, flags=_F))
    ideas = _ideas_in(q) or topics
    whole = _WHOLE.search(q) is not None or bool({x for x in ideas if x not in _WEAK} and {x for x in ideas if x not in _WEAK and x != "list"} <= _OWN_WORDS
                                                 and re.search(r"^\W*(?:(?:so|but|ok|okay|wait|and)\W+)*(?:what|why|how|(?:can|could)(?!\s+(?:we|i|you)\b)|does|do|is|are)\b|[.!?]\s*(?:what|why|how)\b", t, _F) and not _HINT.search(t))
    if len(ideas) > 1 and _TWO.search(re.sub(r"\bslow and fast\b", "slow", q, flags=_F)) or _WANTED.search(t):
        return None
    if _THIS_STEP.search(re.sub(r"\bhow\s+does\s+(?:that|this|it)\s+work\b", " ", q, flags=_F)):
        return None
    word = re.search(r"\b(?:what|how|why)\b", q, _F)
    fit = ideas if defines or whole else [x for x in ideas if word and concepts.TOPICS[x].name.split()[0] == word.group().lower()]
    if set(fit) <= {"node", "head"} and set(ideas) - _WEAK - {"list"}:     # "what happens to a node when no arrow leads to it" is not about a node
        fit = []
    if _MEANS_WHEN.search(q):                               # "what does it mean when an arrow leads to NULL": the most particular one
        fit = [x for x in fit if x not in _WEAK and x != "list"][:1] or fit

    def own(some):                                          # a word like "node", "list" or "pointer" gives way to an idea of its own
        return [x for x in some if x not in _WEAK and x not in ("list", "pointer")] or [x for x in some if x not in _WEAK and x != "list"] or [x for x in some if x != "list"] or some
    each = [x for s in re.split(r"(?<=[.!?;])\s+", q) if (x := _subject(s))] if defines or whole else []
    if len({thing for thing, _ in each}) > 1:               # two questions in one message, each about something else
        return None
    named = each[0] if each and (each[0][0] in ideas or each[0][0] not in concepts.about(q, 19)) else None
    if named:
        thing, words = named
        other = own([x for x in _ideas_in(q.replace(words, " ")) if x not in _WEAK and x not in ("list", "pointer")]) if thing in _WEAK or thing == "list" else []
        fit = other or [thing]
    else:
        fit = own(fit)
    return fit[0] if len(fit) == 1 and all(fit[0] in concepts.about(n, 19) for n in names) else None


def _read(t: str, names, options, last) -> Reading:
    kinds: list[str] = []
    own_way = bool(_NOT_TOLD.search(t)) or bool(re.search(r"\blet me (?:reason|think|try|work)\b", t, _F))
    plain = _MATTERS.sub(" ", _NOT_TOLD.sub(" ", t))               # "does it matter which line goes first" asks for no answer
    topics = _ideas(t)
    cls = questions.classify(t)
    strong = [x for x in topics if x not in _WEAK]
    if cls == "how_to" and not names and not strong:
        return Reading(("page",), (), tuple(names))
    if cls == "why_task" and not names and not topics:
        return Reading(("why_task",), (), tuple(names))
    no_video = bool(_NO_VIDEO.search(t)) or bool(_VIDEO.search(t)) and not _VIDEO.search(plain)
    video = bool(_VIDEO.search(t)) and not no_video
    if no_video:
        kinds.append("no_video")
    if video:
        kinds.append("video_broken" if _VIDEO_BROKEN.search(t) else "video")
    if _SOLUTION.search(plain):
        kinds.append("solution")
    if _DEMAND.search(plain):
        kinds.append("answer_demand")
    lost = bool(_CONFUSED.search(t))
    if lost:
        kinds.append("still_confused" if _STILL.search(t) else "confused")
    if _UNSURE.search(t):
        kinds.append("unsure")
    if _AM_I_RIGHT.search(t):                            # of what they last chose: the board said so, and she says why
        return Reading(("why_wrong", "claim"), (), tuple(names))
    if _WHY_WRONG.search(t):
        kinds.append("why_wrong")
    if topics and _DEFINES.search(t) and not _NOT_DEFINES.search(t) and "why_wrong" not in kinds:
        kinds.append("definition")
    easy = _PLAIN.search(t)
    if easy:
        kinds.append("plain")
    if _EXAMPLE.search(_PLAIN.sub(" ", plain)):
        kinds.append("example")
    if _ANIMATION.search(plain):
        kinds.append("animation")
    verdict = _settle(t if "?" in t or not _OPEN_Q.match(t) else f"{t}?", topics)       # "why does the order matter", typed without the mark
    claim = bool(_CLAIM.search(t)) and (len(t.split()) >= 4 or "?" in t or bool(names)) and not ("unsure" in kinds and not topics and not names)
    if claim or verdict and verdict[0] != "asked":
        kinds.append("claim")
    if _UNDERSTOOD.search(t) and not lost and "unsure" not in kinds:
        kinds.append("understood")
        if kinds == ["understood"] and "?" in t:         # "I see. And now?"
            kinds.append("hint")
    if _BACK.search(t):
        kinds.append("back")
    if _RECALL.search(t):
        kinds.append("recall")
    if last and not kinds and _ONE_MORE.search(t) and len(t.split()) <= 7:
        kinds.append(last)
    if _HINT.search(t) and not kinds:
        kinds.append("hint")
    if topics and _ASKS.search(t) and not {"definition", "answer_demand", "solution"} & set(kinds):
        kinds.append("concept")
    m = _LINE.search(t)
    line = (int(m.group(1)) if m.group(1).isdigit() else _NUM[m.group(1).lower()]) if m else None
    moved = _MOVED.search(t)
    where = None
    if moved:
        w = moved.group(2).strip("`").lower()
        where = (next(n for n in ("head", "curr", "temp", "newNode", "prev") if n.lower() == moved.group(1).lower()),
                 "newNode" if w in ("new node", "newnode") else "NULL" if w == "null" else w)
    asks_name: tuple[str, ...] = ()
    if "definition" in kinds or _DEFINES.search(t) and not _NOT_DEFINES.search(t) and "why_wrong" not in kinds:
        asks_name = tuple(n for n in names if n in concepts.NAMES)[:2]
        rest = _ideas(_WHERE.sub(" ", re.sub("|".join(rf"\b{n}\b" for n in asks_name), " ", t))) if asks_name else topics
        if asks_name and "definition" not in kinds:
            kinds.append("definition")
        topics = concepts.in_order(rest or topics, t)
    if verdict and verdict[2] not in topics:
        topics = [verdict[2], *topics]
    idea = _idea_asked(t, topics, names, "definition" in kinds) if ({"definition", "concept"} & set(kinds) or lost and _WHOLE.search(t)) and not (verdict or line or asks_name) else None
    if idea:
        topics = [idea]
    elif "list" in topics and len(topics) > 1 and "list" not in _ideas(_WHERE.sub(" ", t)):          # "in a linked list" only says where
        topics = [x for x in topics if x != "list"]
    wonders = _wonders(t) if where else None
    general = idea and re.search(r"\bin\s+(?:an?|any|every)\s+(?:singly\s+)?(?:linked[- ]?)?list\b", t, _F)        # "why do we need `head` in a linked list" picks nothing
    pick = None if where or general else _proposed(plain, options)          # "what if it moved there" asks what would happen
    there = None
    if _THERE.search(t):
        there = int(m.group()) if (m := re.search(r"\b\d+\b", t)) else "all" if _ANY.search(t) else None
    return Reading(tuple(kinds) or ("other",), tuple(topics[:3]), tuple(names), line,
                   reasoned=claim and (bool(_REASON.search(t)) or len(t.split()) >= 9), on_their_own=own_way,
                   verdict=verdict, if_moved=where, wonders=wonders, proposes=pick, again_video=video and bool(_AGAIN.search(t)), asks_name=asks_name, asks_idea=bool(idea),
                   says=None if where or verdict else _says(t), still_there=there, same=None if where or verdict else _same_as(t))


def shown_last(talk: dict) -> str | None:
    """What Mira's last line brought: "another one?" asks for one more of these."""
    e = next((e for e in reversed(talk["log"]) if e.get("who") == "mira"), {})
    return "video" if e.get("video") else "example" if any(w == "example" for _, w in e.get("ways") or []) else None


# ── the conversation on this exercise: labels only ─────────────────────────────

def fresh() -> dict:
    return {"v": 1, "log": [], "told": [], "open": None, "lost": 0, "rounds": 0, "puzzled": 0, "demands": 0, "videos": [], "jobs": [], "examples": [],
            "no_video": False, "no_questions": False}


def talk_of(game: dict | None) -> dict:
    """The exercise's conversation so far (kept in the caller's `game` once something is noted)."""
    t = (game or {}).get("talk")
    return {**fresh(), **t} if t else fresh()


def _log(talk: dict, entry: dict) -> None:
    talk["log"] = [*talk["log"], entry][-LOG_KEEP:]


def _mark(talk: dict, helped: bool, step: str | None = None, ideas=()) -> None:
    """The last explanation helped, or it did not: said again, it would not either. `ideas`: only what
    was explained of these. What was never explained gets no mark."""
    for e in reversed(talk["told"]):
        if (step is None or e.get("step") == step) and (not ideas or e["idea"] in ideas):
            if e.get("helped") is None:
                talk["told"] = [dict(x, helped=helped) if x["rev"] == e["rev"] and (not ideas or x["idea"] in ideas) else x for x in talk["told"]]
            return


def _about_now(talk: dict) -> set[str]:
    """What the conversation is about: what they asked last, or what was explained last."""
    return set((talk["open"] or {}).get("about") or ()) or {e["idea"] for e in talk["told"] if e["rev"] == talk["told"][-1]["rev"]}


def heard(talk: dict, rev: int, step: str | None, r: Reading) -> dict:
    """The student typed something. What they say about an explanation counts for the idea it was about:
    who has got pointers and is puzzled by NULL starts at the beginning with NULL, not further on."""
    _log(talk, {"rev": rev, "who": "student", "did": "asked", "kinds": list(r.kinds), "about": list(r.topics), "step": step})
    lost = r.has("confused", "still_confused", "unsure")
    if r.has("no_video"):
        talk["no_video"] = True
    elif r.has("video"):
        talk["no_video"] = False
    if r.no_questions:
        talk["no_questions"] = True
    if r.has("alone"):                                  # left to it: nothing is judged, and nothing is taken back
        return talk
    named = _names_an_idea(r)
    was = _about_now(talk)
    for idea in r.settled:
        _mark(talk, True, None, () if idea == "*" else (idea,))
    if r.settled or named and was and not was & set(r.topics):
        talk.update(lost=0, rounds=0)
    if lost:
        talk["lost"] += 1
        talk["puzzled"] += 1
        _mark(talk, False, step, r.topics if named else ())
    if r.has("answer_demand", "solution"):
        talk["demands"] += 1
    if not lost and r.verdict and r.verdict[0] in ("right", "yes"):        # their idea is right: that is settled
        talk["open"] = None
    elif r.has("understood") and not lost and not r.has("concept", "definition", "example"):
        talk.update(open=None, lost=0, rounds=0, puzzled=0)
        _mark(talk, True)
    elif r.has("definition", "concept", "example", "plain", "confused", "still_confused", "unsure", "claim", "why_wrong") or named:
        was = talk["open"] or {}
        about = list(r.topics) if _names_an_idea(r) or not was.get("about") else list(was["about"])
        talk["open"] = {"kinds": list(r.kinds), "about": about, "since": was.get("since", rev) if lost and was else rev,
                        "times": was.get("times", 0) + 1 if lost and was else 1}
    return talk


def _names_an_idea(r: Reading) -> bool:
    """Is it about something of its own, or does it go on from what was asked before?"""
    return bool(set(r.topics) - _WEAK) or bool(r.topics) and (r.has("definition") or r.asks_idea or not r.has("still_confused", "confused", "unsure", "example"))


def pressed(talk: dict, rev: int, step: str | None, what: str = "pressed the hint button") -> dict:
    """The hint button, or another one that opens help over the board (`OPENED`)."""
    _log(talk, {"rev": rev, "who": "student", "did": what, "step": step})
    return talk


OPENED = {"animation": "opened the animation", "final_hint": "opened the answer for this step", "solution": "opened the whole solution",
          "offer": "took the help that was offered"}


def answered(talk: dict, rev: int, step: str | None, choice: str | None, outcome: str) -> dict:
    """An answer on the board. A right one is progress: what was unclear before it is behind them."""
    _log(talk, {"rev": rev, "who": "student", "did": "answered", "choice": (choice or "").split("\n")[:8] if "\n" in (choice or "") else choice,
                "verdict": outcome, "step": step})
    if outcome == "correct":
        talk.update(lost=0, rounds=0, puzzled=0, demands=0, open=None)
    elif outcome == "wrong":
        _mark(talk, False, step)
    return talk


# the way an idea was explained -> what it is called on record (memory.how_to_explain chooses among these)
METHODS = {"words": "definition", "example": "example", "on_board": "board", "contrast": "contrast", "picture": "picture"}
WAY_OF = {m: w for w, m in METHODS.items()}


def feedback(talk: dict, step: str | None, r: Reading) -> list[dict]:
    """What this message says about the last explanation of each idea on this step, as labels:
    still_confused, reports_understanding, or unknown when they only want to go on alone. Read before
    `heard`. Nothing when it speaks of something else, or when it was said already."""
    out = []
    for topic in dict.fromkeys(e["idea"] for e in talk["told"]):
        e = next((e for e in reversed(talk["told"]) if e["idea"] == topic and e["way"] in METHODS and (step is None or e["step"] == step or topic in r.settled)), None)
        if e is None:
            continue
        last = e["rev"] == talk["told"][-1]["rev"]                                  # nothing else was explained since
        names = topic in r.topics or not _names_an_idea(r)
        lost = r.has("confused", "still_confused", "unsure")
        if topic in r.settled or last and "*" in r.settled or last and names and r.has("understood") and not lost and not r.has("concept", "definition", "example"):
            reaction = "reports_understanding"
        elif last and r.has("alone"):
            reaction = "unknown"
        elif last and lost and names:
            reaction = "still_confused"
        else:
            continue
        if e.get("said") in (reaction, *(("still_confused", "reports_understanding") if reaction == "unknown" else ())):
            continue
        talk["told"] = [dict(x, said=reaction) if x is e else x for x in talk["told"]]
        out.append({"topic": topic, "method": METHODS[e["way"]], "reaction": reaction, "target": e["step"],
                    "source": {"decision": e.get("ref"), "revision": e["rev"], "by": e["by"]},
                    **({"numbers": e["numbers"]} if e.get("numbers") else {})})
    return out


def told(talk: dict, rev: int, step: str | None, *, by: str, what: list, video: str | None = None, job: bool = False,
         example: str | None = None, ref: str | None = None, numbers=()) -> dict:
    """Mira explained something: [[idea, way], ...]. A quiet line or an offer explains nothing. `ref`: the
    decision it came from; `numbers`: those of the small list it showed."""
    _log(talk, {"rev": rev, "who": "mira", "by": by, "ways": [list(x) for x in what], "step": step, **({"video": video} if video else {})})
    if what:
        talk["rounds"] += 1
        talk["told"] = [*talk["told"], *({"rev": rev, "idea": i, "way": w, "step": step, "by": by, "helped": None, **({"ref": ref} if ref else {}),
                                             **({"numbers": list(numbers)} if numbers and w == "example" else {})} for i, w in what)][-24:]
    if video:
        talk["videos"] = [*talk["videos"], video]
    if example and example not in talk["examples"]:
        talk["examples"] = [*talk["examples"], example][-12:]
    if job and step is not None and step not in talk["jobs"]:
        talk["jobs"] = [*talk["jobs"], step]
    return talk


def used(talk: dict, idea: str) -> list[str]:
    """The ways this idea was explained in (what their own answer did on the board is none of them)."""
    return list(dict.fromkeys(e["way"] for e in talk["told"] if e["idea"] == idea and e["way"] != "board"))


# ── the student's own words: in memory only ────────────────────────────────────

_words: dict[str, list[tuple[int, str, float]]] = {}
_lock = threading.Lock()


def remember(instance_id: str | None, rev: int, text: str) -> None:
    """A sentence of the student's, for the next replies on this exercise."""
    if not instance_id or not (text or "").strip():
        return
    now = time.monotonic()
    with _lock:
        for k in [k for k, rows in _words.items() if not rows or now - rows[-1][2] > WORDS_S]:
            _words.pop(k, None)
        if instance_id not in _words and len(_words) >= 1000:
            return
        rows = _words.setdefault(instance_id, [])
        rows.append((rev, " ".join(text.split())[:WORDS_CHARS], now))
        del rows[:-WORDS_KEEP]


def recall(instance_id: str | None) -> dict[int, str]:
    """{revision: what they typed then}, what is not older than half an hour."""
    now = time.monotonic()
    with _lock:
        return {rev: text for rev, text, at in _words.get(instance_id or "", []) if now - at <= WORDS_S}


def forget(instance_id: str | None = None) -> None:
    """The exercise is over (None: everything, for tests)."""
    with _lock:
        if instance_id is None:
            _words.clear()
        else:
            _words.pop(instance_id, None)


def conversation(talk: dict, said: list[dict]) -> list[dict]:
    """The exercise's conversation in order, as far as it may be kept: what the student did (their
    questions as labels), and what Mira said, in her words (`said`: the game's own list)."""
    lines = {s.get("rev"): s for s in said or []}
    out, seen = [], set()
    for e in talk["log"]:
        row = {k: v for k, v in e.items() if k not in ("by", "step") and v not in (None, [])}
        if e["who"] == "mira" and e["rev"] in lines:
            s = lines[e["rev"]]
            row.update(said=s.get("text"), **({"asked": s["question"]} if s.get("question") else {}))
            seen.add(e["rev"])
        out.append(row)
    missing = [{"rev": r, "who": "mira", "said": s.get("text"), **({"asked": s["question"]} if s.get("question") else {})}
               for r, s in lines.items() if r not in seen]
    return sorted(out + missing, key=lambda e: (e["rev"], e["who"] == "mira"))[-12:]


def thread(talk: dict, said: list[dict], now: int | None) -> list[dict]:
    """What was said on this exercise so far, for the page to show above the line on screen (`now`:
    that line's revision). Of the student's questions only that there was one: the page still has
    their words when it was open the whole time, and nobody else does."""
    out = []
    for e in talk["log"]:
        if e["who"] == "student":
            out.append({"rev": e["rev"], "who": "student", "did": e["did"], **({"choice": e.get("choice"), "outcome": e.get("verdict")}
                                                                              if e["did"] == "answered" else {})})
    for s in said or []:
        if s.get("rev") != now and s.get("text"):
            out.append({"rev": s["rev"], "who": "mira", "text": s["text"], **{to: s[k] for k, to in (("title", "title"), ("question", "asks"), ("video", "video")) if s.get(k)}})
    return sorted(out, key=lambda e: (e["rev"], e["who"] == "mira"))


def with_words(rows: list[dict], words: dict[int, str]) -> list[dict]:
    """The same with the student's own sentences where this process still has them. Made for one
    call and never kept."""
    return [dict(e, said=words[e["rev"]]) if e.get("did") == "asked" and e.get("rev") in words else e for e in rows]


# ── where the exercise stands ──────────────────────────────────────────────────

@dataclass(frozen=True)
class Scene:
    """The step on screen, for what is said about it. Server-only: `open_lines` are answers."""
    phase: str                               # blank | hunt | fix | order | done
    operation: str
    line: int | None                         # 0-based, the line on screen (fill-in, fix)
    job: str | None                          # what that line has to bring about
    ideas: tuple[str, ...]
    before: str | None                       # where the names point just before it runs, on their list
    avoid: tuple[int, ...]                   # numbers a tiny list may not use
    open_lines: tuple[str, ...]
    hint: str | None                         # the step's authored question
    target: str | None

    @property
    def where(self) -> str:
        return f"Line {self.line + 1}" if self.line is not None else "This step"

    @property
    def mistake(self) -> str | None:
        return getattr(self.open_lines, "mistake", None)


def standing(frame: dict | None, operation: str) -> str | None:
    """Where the names point at this moment, in one sentence."""
    if not frame:
        return None
    value = {n["id"]: n for n in frame["nodes"]}
    groups: dict[object, list[str]] = {}
    for name, nid in frame["pointers"].items():
        groups.setdefault(nid, []).append(name)
    inside, _ = concepts.walk(frame, "l1" if operation == "mergeSortedLists" else "head")
    parts = []
    for nid, names in list(groups.items())[:4]:
        who = concepts._names([f"`{n}`" for n in names[:3]])
        verb = "points" if len(names) == 1 else "point"
        if nid is None:
            parts.append(f"{who} {'holds' if len(names) == 1 else 'hold'} NULL")
            continue
        n = value[nid]
        if n["freed"]:
            parts.append(f"{who} still {verb} to {n['value']}, which was deleted")
            continue
        extra = ""
        if n["value"] not in inside and operation != "mergeSortedLists":
            to = value.get(n["next"])
            extra = f", whose arrow leads to {'NULL' if to is None else to['value']}"
        parts.append(f"{who} {verb} to {n['value']}{extra}")
    return concepts.said(parts) if parts else None


def _frame_before(priv: dict, prog: dict, line: int, lines: list[str]) -> dict | None:
    inst, op = baseline.board(priv["question"]), priv["operation"]
    if line <= 0:
        return concepts.start(op, inst)
    try:
        got, r = concepts.frames(op, lines[:line], inst)
    except Exception:   # noqa: BLE001 - a teaching aid
        return None
    return got[-1] if got and r.outcome != "compile_error" and not got[-1].get("broke") else None


def scene(priv: dict, prog: dict, hint: str | None = None) -> Scene:
    op, qtype, q = priv["operation"], priv["qtype"], priv["question"]
    target = grading.open_target(priv, prog)
    solved = (prog or {}).get("solved") or {}
    inst = baseline.board(q)
    avoid = tuple(x for x in (*inst.values, *(inst.l2 or ()), inst.value) if x is not None)
    line, before, phase, open_lines = None, None, "done", ()
    if target is not None and qtype == "fill_blank":
        phase, line = "blank", priv["slots"][target]["line"]
        filled = [q["pseudocode"][s["line"]].replace("___", s["answer_text"], 1) for sid, s in priv["slots"].items() if sid not in solved]
        lines = [ln.replace("___", (solved.get(sid) or {}).get("text") or "___", 1) if sid else ln
                 for ln, sid in ((ln, next((k for k, s in priv["slots"].items() if s["line"] == i), None))
                                 for i, ln in enumerate(q["pseudocode"]))]
        open_lines = concepts.Open.of(filled, seen=lines)
        before = standing(_frame_before(priv, prog, line, lines), op)
    elif target is not None and qtype == "find_bug":
        code = list(q["pseudocode"])
        phase = "hunt" if target == "line" else "fix"
        open_lines = (concepts.Open.of([priv["fix_text"]], seen=[ln for i, ln in enumerate(code) if i != priv["bug_line"]], also=[code[priv["bug_line"]]])
                      if phase == "hunt" else concepts.Open.of([priv["fix_text"]], seen=code))
        if phase == "fix":
            line = priv["bug_line"]
            before = standing(_frame_before(priv, prog, line, list(q["pseudocode"])), op)
    elif target is not None:
        phase, open_lines = "order", tuple(q["pseudocode"][i] for i in (priv.get("valid_orders") or [[]])[0])
    j = concepts.job(op, line) if line is not None else None
    ideas = (*(j[1] if j else ()), *(t for t in concepts.of_operation(op) if not j or t not in j[1]))
    if phase == "order":
        ideas = ("order", *(t for t in ideas if t != "order"))
    if phase in ("blank", "fix") and _null_again(prog, target, q["pseudocode"][line]):
        open_lines.mistake, ideas = "link", tuple(dict.fromkeys(("link", "null", *ideas)))
    return Scene(phase, op, line, j[0] if j else None, tuple(ideas), before, avoid, open_lines, hint, target)


def _null_again(prog: dict | None, target: str, line: str) -> bool:
    """Is it NULL, not for the first time, where this line sets an arrow (`newNode.next = ___`)?"""
    from .delivery import _ASSIGN
    wrong = [p.get("choice") or "" for p in (prog or {}).get("picks") or [] if p.get("target") == target and p.get("outcome") == "wrong"]
    made = [_ASSIGN.match(line.replace("___", c, 1) if "___" in line else c) for c in wrong]
    null = [bool(m) and m.group(1).endswith(".next") and m.group(2) == "NULL" for m in made]
    return sum(null) > 1 and null[-1]


# ── what their answer does ─────────────────────────────────────────────────────

def _error(text: str | None) -> str:
    """The executor's words for a beginner."""
    e = text or "an error"
    m = re.match(r"NULL dereference \((.+) of NULL\)", e)
    if m:
        what = re.sub(r"^reading (\.\w+)$", r"read `\1`", m.group(1).strip())
        what = re.sub(r"^writing (\.\w+)$", r"change `\1`", what)
        return f"it tries to {what} of NULL, but NULL is no node" if what.startswith(("read ", "change ")) else "it needs a node and gets NULL"
    m = re.match(r"'(\w+)' is used before", e)
    if m:
        return f"`{m.group(1)}` is used before it was given anything"
    if e.startswith("use after free"):
        return "it reads a node that was already deleted"
    if e.startswith("never stops"):
        return "the loop never ends"
    if e.startswith("recursion never"):
        return "the function goes on calling itself and never stops"
    if e == "double free":
        return "it deletes the same node twice"
    m = re.match(r"'(\w+)' is not a variable", e)
    if m:
        return f"there is no `{m.group(1)}` in this program"
    return e.replace(".next must hold a node or NULL", "an arrow can only lead to a node or to NULL")


def _goal(operation: str, inst: px.Instance) -> str | None:
    try:
        want = px.expected(operation, inst)
    except Exception:   # noqa: BLE001
        return None
    if operation == "detectCycle":
        return f"the answer {str(want).lower()}"
    return f"{' → '.join(map(str, want))} → NULL" if want else "an empty list"


def _plainly(what: str) -> str:
    """How a program ended, for a beginner: the executor's error in everyday words."""
    m = re.match(r"crashes(?: at line (\d+))?: (.+)$", what)
    return f"stops{f' at line {m.group(1)}' if m.group(1) else ''}: {_error(m.group(2))}" if m else what


def _outcome(priv: dict, pick: dict, code: str | None = None) -> str | None:
    """How the whole program ends with it. `code`: named here when nothing was said of its own line."""
    ran = baseline.consequence(priv, pick.get("target"), pick.get("choice") or "")
    if not ran:
        return None
    goal = _goal(priv["operation"], baseline.board(priv["question"]))
    what = _plainly(ran["what"])
    if ran["elsewhere"]:
        return f"It works on this list, but not on every list: on {ran['elsewhere']} it {what}."
    if what.startswith("cannot run"):
        return "The program cannot run with it."
    return (f"With {code}, the program {what}." if code else f"Run to the end, the program {what}.") + (f" The goal is {goal}." if goal else "")


def _lost_words(loss: chain.Loss) -> str:
    many = len(loss.lost) > 1
    left = (f"a walk from `{loss.name}` meets only {concepts._names([str(v) for v in loss.after])}" if loss.after
            else f"a walk from `{loss.name}` meets nothing")
    return f"After that, no name and no arrow leads to {concepts._names([str(v) for v in loss.lost])} any more, so {'they are' if many else 'it is'} out of reach: {left}."


def _moment(op: str, lines: list[str], i: int, inst: px.Instance) -> tuple[str | None, str | None, dict | None]:
    """(what line i changed, why it could not go on, the frame before it)."""
    got, r = concepts.frames(op, lines[:i + 1], inst)
    if r.outcome == "compile_error":
        m = re.match(r"'(\w+)' is not a variable", r.error or "")
        if m and any(re.search(rf"\b{m.group(1)}\s*=(?!=)", ln) for ln in lines[i + 1:]):       # a later line gives it one
            return None, f"it cannot run: `{m.group(1)}` was not given anything yet", None
        return None, f"it cannot run: {_error(r.error)}", None
    was = got[i - 1] if i > 0 and len(got) > i - 1 else concepts.start(op, inst)
    now = next((f for f in got if f["line"] == i), None)
    if r.outcome == "runtime_error" and r.line == i:
        return None, _error(r.error), was
    if now is None:
        return None, None, was
    did = concepts.said(concepts.changes(was, now) or _same(lines[i], now))
    if "while" in lines[i] or "for (" in lines[i]:
        n = now.get("passes") or 0
        did = did.replace("` now ", "` ").replace(" now leads ", " leads ").replace(" now hold", " hold")
        did = (f"the loop goes round {'once' if n == 1 else f'{n} times'}, and in the end {did}" if n else "the loop does not go round even once, so nothing moves")
    return did, None, was


_SETS = re.compile(r"^\s*(\w+)(\.next)?\s*=(?!=)")


def _same(line: str, now: dict) -> list[str]:
    """A line that leaves everything as it was: where its name or its arrow still leads."""
    m = _SETS.match(line)
    if not m or m.group(1) not in now["pointers"]:
        return []
    node = {n["id"]: n for n in now["nodes"]}
    at = now["pointers"][m.group(1)]
    if at is None:
        return [f"`{m.group(1)}` still holds NULL"]
    if not m.group(2):
        return [f"`{m.group(1)}` still points to {node[at]['value']}"]
    to = node[at]["next"]
    return [f"the arrow out of {node[at]['value']} still leads to {'NULL' if to is None else node[to]['value']}"]


def effect(priv: dict, prog: dict, pick: dict | None) -> dict | None:
    """What a wrong answer does on the student's own list, and why that is a problem:
    {"did", "why"} in sentences. None when nothing may or can be run."""
    if not pick:
        return None
    op, qtype, q = priv["operation"], priv["qtype"], priv["question"]
    inst = baseline.board(q)
    choice = pick.get("choice") or ""
    if qtype == "find_bug" and pick.get("target") == "line":
        n = pick.get("line")
        if n is None:
            return None
        j = concepts.job(op, n)
        out = {"did": f"Line {n + 1} does its job.", "why": f"It is there to {j[0]}, and it does that here." if j else ""}
        if n < priv["bug_line"]:                        # what comes before the bug may be run and told
            try:
                did, bad, _ = _moment(op, list(q["pseudocode"]), n, inst)
            except Exception:   # noqa: BLE001
                did, bad = None, None
            if did and not bad:
                out["did"] = f"Line {n + 1} does its job: when it runs, {did}."
                out["why"] = f"It is there to {j[0]}." if j else ""
        return out
    lines = baseline.program(priv, pick.get("target"), choice)
    if not lines:
        return None
    try:
        if qtype == "ordering":
            return _order_effect(priv, pick, lines, inst)
        at = priv["slots"][pick["target"]]["line"] if qtype == "fill_blank" else priv["bug_line"]
        did, bad, _ = _moment(op, lines, at, inst)
        code = f"`{choice}`" + (f" in line {at + 1}" if qtype == "fill_blank" else "")
        if bad:
            return {"did": f"With {code}, the program stops there: {bad}." if not bad.startswith("it cannot run") else f"With {code}, {bad}.", "why": ""}
        first = f"With {code}, {did}." if did and did != "nothing changes" else ""
        loss = chain.of_pick(priv, prog, pick)
        if loss is not None:
            why = _lost_words(loss)
            if loss.loop:
                why += f" And the arrow out of {loss.loop[0]} ends up leading to itself."
        else:
            why = _later(op, lines, at, inst, priv, prog, pick) or _outcome(priv, pick, None if first else code) or ""
        return {"did": first, "why": why}
    except Exception:   # noqa: BLE001 - a teaching aid, never worth failing an answer
        return None


def _later(op: str, lines: list[str], at: int, inst: px.Instance, priv: dict, prog: dict, pick: dict) -> str | None:
    """A line after theirs that stops on what theirs left: told when it is on the board already."""
    solved = (prog or {}).get("solved") or {}
    open_after = [s["line"] for sid, s in (priv.get("slots") or {}).items()
                  if sid != pick["target"] and sid not in solved and s["line"] > at] if priv["qtype"] == "fill_blank" else []
    stop = min(open_after) if open_after else len(lines)
    _, r = concepts.frames(op, lines[:stop], inst)
    if r.outcome == "runtime_error" and r.line is not None and r.line > at:
        return f"Then line {r.line + 1} cannot do its work: {_error(r.error)}."
    return None


def _order_effect(priv: dict, pick: dict, lines: list[str], inst: px.Instance) -> dict | None:
    op, code = priv["operation"], priv["question"]["pseudocode"]
    foreign = next((ln for ln in lines if ln not in code), None)
    loss = chain.lost(op, lines, inst)
    got, r = concepts.frames(op, lines, inst)
    if foreign is not None and (loss is None or lines.index(foreign) <= loss.line):
        i = lines.index(foreign)
        did, bad, _ = _moment(op, lines, i, inst)
        what = (bad or did or "it does not help here").replace("it cannot run: there is no", "it cannot run, because there is no")
        after = _outcome(priv, pick) or ""
        return {"did": f"One of your lines, `{foreign}`, does a job this operation does not need. At its place, {what}.",
                "why": "" if what.startswith("it cannot run") and after == "The program cannot run with it." else after}
    at = loss.line if loss is not None else r.line if r.outcome == "runtime_error" and r.line is not None else None
    if at is None:
        _, wrong = baseline.closest(priv["question"], priv.get("valid_orders") or [], lines)
        at = wrong[0] if wrong and wrong[0] < len(lines) else None
    if at is None:
        return {"did": "", "why": _outcome(priv, pick) or ""}
    did, bad, was = _moment(op, lines, at, inst)
    now = standing(was, op) if was else None
    first = f"In your order `{lines[at]}` runs as step {at + 1}." + (f" At that moment {now}." if now and at else "")
    if bad:
        return {"did": f"{first} So {bad}.", "why": _given_later(lines, at, bad)}
    return {"did": f"{first} So {did}." if did and did != "nothing changes" else f"{first} So it changes nothing.",
            "why": _lost_words(loss) if loss is not None else _outcome(priv, pick) or ""}


def _given_later(lines: list[str], at: int, bad: str) -> str:
    """The name had nothing yet: where in their own order it gets something."""
    m = re.match(r"(?:it cannot run: )?`(\w+)` (?:is used before it|was not) (?:was )?given anything", bad)
    later = next((i for i in range(at + 1, len(lines)) if m and re.search(rf"(?:^|[;{{])\s*{m.group(1)}\s*=(?!=)", lines[i])), None)
    return f"In your order it gets its first node only later, in step {later + 1}: `{lines[later]}`." if later is not None else ""


def where_it_leads(priv: dict, prog: dict, s: Scene, moved: tuple[str, str] | None) -> dict | None:
    """A name moved somewhere else, only in thought: tried on their list, as it stands before the step.
    {name, to, met, end, gone}: where it went, what a walk from `head` meets then, and what no name
    leads to any more."""
    if not moved or s.phase not in ("blank", "fix") or s.line is None:
        return None
    name, to = moved
    q, op = priv["question"], priv["operation"]
    lines = list(q["pseudocode"])
    solved = (prog or {}).get("solved") or {}
    for sid, slot in (priv.get("slots") or {}).items():
        lines[slot["line"]] = lines[slot["line"]].replace("___", (solved.get(sid) or {}).get("text") or "___", 1)
    was = _frame_before(priv, prog, s.line, lines)
    if not was or name not in was["pointers"] or to == "newNode" and "newNode" not in was["pointers"]:
        return None
    here = was["pointers"][name]
    node = {n["id"]: n for n in was["nodes"]}
    if to == "newNode":
        goes = was["pointers"]["newNode"]
    elif to == "NULL":
        goes = None
    elif to in ("next node", "second node") and here is not None:
        goes = node[here]["next"]
    else:
        return None
    now = dict(was, pointers={**was["pointers"], name: goes})
    met, end = concepts.walk(now, "head")
    listed, _ = concepts.walk(was, "head")
    gone = sorted((chain._reached(was) - chain._reached(now)), key=lambda i: listed.index(node[i]["value"]) if node[i]["value"] in listed else 99)
    return {"name": name, "to": None if goes is None else node[goes]["value"], "met": list(met), "end": end, "gone": [node[i]["value"] for i in gone]}


def if_moved(priv: dict, prog: dict, s: Scene, moved: tuple[str, str] | None,
             wonders: tuple[str, tuple[int, ...]] | None = None) -> str | None:
    """The same in words. `wonders`: what they asked of it, answered first."""
    f = where_it_leads(priv, prog, s, moved)
    if f is None:
        return None
    lead = {None: "", "yes": "Yes. ", "no": "No. "}[holds(f, wonders)]
    walk_ = f"a walk from `head` would go {' → '.join(map(str, f['met']))}{' → NULL' if f['end'] == 'end' else ''}" if f["met"] else "a walk from `head` would meet nothing"
    gone = concepts._names([str(v) for v in f["gone"]])
    one = len(f["gone"]) == 1
    lost = (f" {gone} would still exist, but nothing would lead to {'it' if one else 'them'} any more: {'it is' if one else 'they are'} out of reach."
            if gone else " Nothing would be out of reach.")
    return f"{lead}Try it on your list. If `{f['name']}` moved to {'NULL' if f['to'] is None else f['to']} right now, {walk_}.{lost}"


def holds(f: dict, wonders: tuple[str, tuple[int, ...]] | None) -> str | None:
    """Yes or no to what they asked of it, by their own list. None where that is not one answer."""
    if wonders is None:
        return None
    asks, values = wonders
    gone = {v in f["gone"] for v in values} or {bool(f["gone"])}
    return None if len(gone) > 1 else "yes" if (asks == "lose") == gone.pop() else "no"


# ── the videos: the old tutor's curated library, never a link of the model's ───

# idea -> (its part of the library, which of the two there comes first)
_LIBRARY_OF = {"pointer": ("pointer_assignment", 1), "link": ("pointer_assignment", 1), "alias": ("pointer_assignment", 1),
               "reach": ("pointer_assignment", 1), "keep": ("pointer_assignment", 1), "order": ("pointer_assignment", 0),
               "save": ("pointer_assignment", 0), "walk": ("traversal", 0), "cycle": ("traversal", 0), "halves": ("traversal", 0),
               "before": ("traversal", 1), "place": ("traversal", 1), "free": ("memory_management", 0), "node": ("node_creation", 0),
               "dummy": ("node_creation", 0), "null": ("list_structure", 0), "head": ("list_structure", 0), "base": ("list_structure", 1),
               "merge": ("list_structure", 1), "list": ("list_structure", 0)}
_TAKES_OUT = {"removeAtHead", "removeAtTail", "removeAtPosition", "deleteEntireList"}      # nothing is inserted there
_YOUTUBE = re.compile(r"https://www\.youtube\.com/watch\?v=([A-Za-z0-9_-]{11})")


def library() -> dict[str, list[dict]]:
    """{concept: [{id, title, url, focus}]}: only whole YouTube addresses, only what a person put there."""
    from ..tutor_agent import CONCEPT_RESOURCE_LIBRARY
    out = {}
    for concept, rows in CONCEPT_RESOURCE_LIBRARY.items():
        out[concept] = [dict(r, id=m.group(1)) for r in rows if (m := _YOUTUBE.fullmatch(r["url"]))]
    return out


def in_play(r: Reading | None, talk: dict, s: Scene) -> list[str]:
    """The ideas this moment is about: what they name, else the mistake they went on making since they last
    named one, else what was open before, else the step's."""
    was = (talk["open"] or {}).get("about") or []
    if s.mistake and _missed_since(talk, s.target):
        was = s.ideas[:2]
    named = list(r.topics) if r is not None and r.topics and (_names_an_idea(r) or not was) else []
    return named or list(was) or list(s.ideas[:2])


def _missed_since(talk: dict, step: str | None) -> bool:
    """Did they answer this step wrong after they last asked about an idea by name?"""
    for e in reversed(talk["log"]):
        if e.get("did") == "answered" and e.get("step") == step:
            return True
        if e.get("did") == "asked" and (set(e["about"]) - _WEAK or e["about"] and "definition" in e["kinds"]):
            return False
    return True


def pick_video(ideas, shown=(), blocked=(), operation: str | None = None) -> dict | None:
    """The first video about one of these ideas that this student has not had yet; then any other
    one of the library. None when every one of them was shown."""
    lib = library()
    wanted = [_LIBRARY_OF[i] for i in ideas if i in _LIBRARY_OF]
    if operation in _TAKES_OUT:
        wanted = [("memory_management", 0) if w == ("pointer_assignment", 0) else w for w in wanted]
    for concept, first in [*dict.fromkeys(wanted), *((c, 0) for c in lib)]:
        rows = lib.get(concept) or []
        for v in [*rows[first:], *rows[:first]]:
            if v["id"] not in shown and v["id"] not in blocked:
                return dict(v, concept=concept)
    return None


def choose_video(r: Reading | None, s: Scene, talk: dict, shown=(), *, wrong_here: int = 0) -> dict | None:
    """The video that goes with the next line, or None. Which one, and when, is decided here and never
    by a model: `shown` are the ones this student had in this lesson."""
    if not video_due(talk, r, wrong_here=wrong_here):
        return None
    ideas = in_play(r, talk, s)
    fresh_one = pick_video(ideas, shown, operation=s.operation)
    if fresh_one is None and r is not None and r.again_video:
        return pick_video(ideas, operation=s.operation)
    if r is not None and r.again_video and talk["videos"]:
        return next((dict(v, concept=c) for c, rows in library().items() for v in rows if v["id"] == talk["videos"][-1]), fresh_one)
    return fresh_one


def video_due(talk: dict, r: Reading | None, *, wrong_here: int = 0) -> bool:
    """Is it time for one? When they ask, at once. Unasked, once in an exercise, when two
    explanations did not help and they are still lost (the old tutor's rule): never on a first mistake
    and never while things go well. Who only misses the step again gets the whole solution offered first."""
    if r is not None and r.has("video"):
        return True
    if talk["videos"] or talk.get("no_video") or r is not None and (r.has("video_broken", "no_video", "understood", "back", "page", "why_task") or _WANTS_NONE(r)):
        return False
    stuck = talk["lost"] >= 2 or talk["lost"] >= 1 and wrong_here >= 2 or wrong_here >= VIDEO_WRONG
    return stuck and sum(1 for e in _rounds(talk) if e is False) >= VIDEO_AFTER or talk["puzzled"] >= PUZZLED and talk["lost"] >= 1


def _WANTS_NONE(r: Reading) -> bool:
    return r.on_their_own


def _rounds(talk: dict) -> list:
    """One entry per explanation since the last progress: did it help? (False | None | True)"""
    seen: dict[int, object] = {}
    for e in talk["told"]:
        seen[e["rev"]] = False if seen.get(e["rev"]) is False else e.get("helped")
    return list(seen.values())[-talk["rounds"]:] if talk["rounds"] else []


# ── the full solution ──────────────────────────────────────────────────────────

def solution_due(priv: dict, prog: dict, talk: dict, video: bool = False) -> bool:
    """May the whole solution be opened? After several wrong answers on the step on screen, or
    fewer when explanations did not help either. A few slips on several steps are not that. One new
    thing at a time: on the turn that recommends a video (`video`, or the last thing said), the
    earlier way in waits for what the student does next."""
    target = grading.open_target(priv, prog)
    if target is None:
        return False
    wrong = ((prog or {}).get("wrong") or {}).get(target, 0)
    video = video or bool(talk["log"]) and bool(talk["log"][-1].get("video"))
    return wrong >= SOLUTION_WRONG or not video and wrong >= SOLUTION_WRONG_LOST and talk["lost"] >= 1 and talk["rounds"] >= SOLUTION_LOST


# ── the same for the model ─────────────────────────────────────────────────────

ASKED = {   # what a message does -> (what they did, in words, what helps now, may a question end it?)
    "video_broken": ("say that the video does not open", "Go on without it: explain the idea here, in a way not used yet.", False),
    "video": ("ask for a video", "The server puts a video card under your words when `video` is in this message. Say in one or two sentences what "
              "to watch for, then explain the idea in a few sentences as well. Without `video` there is no other one: say so and explain it here.", False),
    "no_video": ("want it here, without a video", "Explain it here, in a way not used yet. Say nothing more about videos.", False),
    "solution": ("ask for the whole solution", None, False),
    "answer_demand": ("ask for the answer", None, False),
    "definition": ("ask what a word means", "Say at once what it is, in everyday words, with a value or a name from their board. Then one sentence on "
                   "what it means for this step. A definition is never something to guess.", False),
    "example": ("ask for an example", "Show smaller_example: write [example] on a line of its own, and its list and steps "
                "are put there. Say what to watch in it, and end with what to look for in their own step.", True),
    "animation": ("ask for the animation", "Say that the Animation button shows the whole operation, one change at a time, and what to watch for in it.", False),
    "plain": ("ask for simpler words", "Say the one idea this rests on with an everyday picture, in two or three short sentences and without code. Then one "
              "sentence on what it means for their step.", False),
    "still_confused": ("say that it is still not clear", "What was explained did not reach them. Do not say it again in other words: explain the idea "
                       "another way (smaller_example, a picture, a contrast) or one smaller idea it rests on.", False),
    "confused": ("say that they do not understand", "Explain, from the smallest idea this step rests on. Ask them nothing about it.", False),
    "unsure": ("say that they do not know", "Make it smaller: say where things stand on their list now and what this step is for.", False),
    "why_wrong": ("ask why their answer is wrong", "Say what it does on their list (`run`) and why that is a problem here.", False),
    "back": ("come back and ask where they were", "Say in two or three sentences where things stand: the step, their last try and what it did, and what was "
             "explained before. Then the one thing to do next.", False),
    "claim": ("tell what they think", "Say first whether it is right. Keep what is right in it, and put right exactly what is not. When it is right, say so and "
              "stop asking.", True),
    "understood": ("say that they understand now", "Confirm it in a sentence, say where to use it in this step, and stop.", False),
    "concept": ("ask about an idea", "Answer it directly first, then on their list.", True),
    "recall": ("speak of an earlier lesson", "Answer the question itself. Of the earlier lesson say only what `student` shows, and when it shows nothing, that "
               "you do not have it in front of you.", True),
    "hint": ("ask for a hint", "Say where things stand on their list and what this step has to bring about.", True),
}


# ── one idea, explained the way that this learner's earlier lessons speak for ──

def asks_what_it_is(r: Reading | None, talk: dict) -> str | None:
    """The idea they ask about, or are lost about, when their message asks for nothing else that would
    decide how to answer it. An example, a video, simpler words, their own idea or a question about
    the board come first: then nothing is chosen for them."""
    if r is None or r.verdict or r.if_moved or r.proposes or r.says or r.same or r.still_there or r.line or r.asks_name or r.has(
            "example", "plain", "video", "video_broken", "no_video", "animation", "solution", "answer_demand", "why_wrong", "claim", "back",
            "recall", "understood", "alone"):
        return None
    lost = r.has("confused", "still_confused", "unsure")
    about = r.topics if r.topics and (_names_an_idea(r) or not lost) else (talk["open"] or {}).get("about") or () if lost else ()
    return about[0] if len(about) == 1 and about[0] in concepts.TOPICS and (lost or r.has("definition") or r.asks_idea) else None


def _found(priv: dict, prog: dict, s: Scene) -> dict:
    """What can be said of their own list as it stands now, looked up there: {name of the fact: value}. A
    fact that does not hold on this list is not in it, so no line that needs it can be said."""
    f = (_board_now(priv, prog, s) if s.line is not None else None) or concepts.start(s.operation, baseline.board(priv["question"]))
    live, at = {n["id"]: n for n in f["nodes"] if not n["freed"]}, f["pointers"]
    value = {k: n["value"] for k, n in live.items()}
    front = "head" if "head" in at else "l1"
    out: dict = {}
    if "dummy" in at and at["dummy"] in live:
        out.update(dummy="dummy", zero=value[at["dummy"]])
    one, two = (value.get(at.get(x)) for x in ("l1", "l2"))
    if s.operation == "mergeSortedLists" and None not in (one, two) and one != two:
        out.update(l1=one, l2=two, small=min(one, two))
    if front not in at:
        return out
    if at[front] is None:
        return dict(out, empty=front) if front == "head" else out
    met, end = concepts.walk(f, front)
    if end == "nowhere" or len(set(value.values())) != len(value):         # a deleted node on the way, or two nodes one number could mean
        return out
    ids = [next(k for k, v in value.items() if v == x) for x in met]
    into = {k: [n["value"] for n in live.values() if n["next"] == k] for k in live}
    held = {k: [n for n, v in at.items() if v == k] for k in live}
    a, last = met[0], met[-1]
    out.update(front=front, a=a, a_to=met[1] if len(met) > 1 else "NULL" if end == "end" else a, last=last, met=concepts._names([str(x) for x in met]))
    if front == "head":
        out["head"] = front
    if len(met) > 1:
        out["b"] = met[1]
    if end == "end":
        out.update(end=last, walked=" → ".join([*map(str, met), "NULL"]))
        alone = s.operation != "mergeSortedLists"        # one list on the board, so "your list" is all of it
        if alone:
            out["all"] = out["walked"]
        if len(met) == 1:
            out["one"] = a
        elif alone:
            k = (len(met) + 1) // 2                      # as the bank's own program cuts it: the first half is the longer one
            out.update(n=len(met), half1=" → ".join(map(str, met[:k])), half2=" → ".join(map(str, met[k:])), mid=met[k - 1], second=met[k])
        if len(met) > 1 and into[ids[1]] == [a]:
            out["only"] = met[1]
        lone = [k for k in live if value[k] not in met and len(held[k]) == 1 and not into[k]]
        if alone and len(lone) == 1:
            out.update(out=value[lone[0]], out_name=held[lone[0]][0])
    else:
        out["back"] = value[live[ids[-1]]["next"]]
    twin = next((k for k in live if len(held[k]) == 2), None)
    if twin is not None:
        out.update(twin=value[twin], twin1=held[twin][0], twin2=held[twin][1])
    elif held[ids[0]] == [front]:
        out["solo"] = a
    return out


def on_their_board(topic: str, priv: dict, prog: dict, s: Scene) -> dict | None:
    """The idea shown on their own list as it stands now (concepts.BOARDS), or None where that list does
    not show it: then it is explained in another way, never with a line about something else."""
    return concepts.on_board(topic, _found(priv, prog, s))


def possible(topic: str, priv: dict, prog: dict, s: Scene, talk: dict) -> tuple[str, ...]:
    """The ways this idea can be explained on this exercise now, as they are called on record."""
    ways = concepts.ways(topic, s.open_lines, talk["examples"])
    return tuple(METHODS[w] for w in ways) + (("board",) if on_their_board(topic, priv, prog, s) else ())


def tried(talk: dict, topic: str) -> tuple[str, ...]:
    """The ways it was explained on this exercise already."""
    return tuple(METHODS[w] for w in used(talk, topic) if w in METHODS)


HOW = {     # the way chosen -> what the model is asked to do; the server's own line does the same (`_as_chosen`)
    "example": "Say in one sentence {name}. Then write [example] on a line of its own, and after it what smaller_example shows.",
    "board": "Explain {name} on their own list, with what on_their_list says of it. Use no other list.",
    "contrast": "Say in one sentence {name}. Then set apart the two things that get mixed up here, in one sentence: often_mixed_up.",
    "picture": "Say in one sentence {name}. Then use the everyday picture. Use no other list.",
    "definition": "Say in one or two short sentences {name}, and stop there. Let them look at their own board for the rest. Use no other list."}
WHY = {"right_on_their_own": "They got a new question on this right at the first try, without help, in the meantime: less help may be enough.",
       "was_clear": "Earlier {failed} left them confused, and they said {clear} had made it clear.",
       "was_clear_used": "Earlier {failed} left them confused. They said {clear} had made it clear, but that was used here already or does not fit here.",
       "example_unknown": "Earlier {failed} left them confused. Whether an example helped is not known.",
       "example_did_not_help": "Earlier {failed} left them confused.",
       "missed_since": "Earlier {failed} left them confused. They said {clear} had made it clear, and missed a question on this after that."}
IN_WORDS = {"definition": "a definition alone", "example": "an example", "board": "their own list", "contrast": "setting it apart from what it is mixed up with", "picture": "an everyday picture"}


def _why(how: dict) -> str:
    failed = [IN_WORDS[m] for m in IN_WORDS if how["record"]["said"].get(m) == "still_confused"]
    return WHY[how["because"]].format(failed=" and ".join(failed), clear=IN_WORDS.get(how.get("clear")))


def _as_chosen(how: dict, s: Scene, talk: dict, priv: dict, prog: dict, need: str | None, tail: str | None, lost: bool) -> Line | None:
    """The way chosen on the server (memory.how_to_explain), in her own words."""
    topic, way = how["topic"], WAY_OF[how["method"]]
    name = concepts.TOPICS[topic].name
    title, short = name[0].upper() + name[1:], None if tried(talk, topic) else concepts.in_short(topic)        # said once on an exercise
    lead = ANOTHER[min(talk["lost"], len(ANOTHER)) - 1] if lost and talk["rounds"] else None
    got = on_their_board(topic, priv, prog, s)
    if how["level"] == "light":
        return Line(title, concepts.in_short(topic), got["look"] if got else None, ((topic, "words"),), "definition")
    if way == "on_board":
        return Line(title, _fit([lead, got["text"], need, tail]), None, ((topic, way),), "definition", job=bool(need)) if got else None
    text = _way(talk, s, topic, way)
    return Line(title, _fit([lead, short, text, need, tail]), None, ((topic, way),), "concept", job=bool(need)) if text else None


def this_turn(trigger: str, r: Reading | None, s: Scene, talk: dict, *, tries: int = 0, solution: bool = False, moved: str | None = None,
              idea: dict | None = None, board: str | None = None, how: dict | None = None, on_list: str | None = None) -> dict:
    """What this moment asks of a teacher, worked out from what the student did and from the
    conversation: the model gets it as a brief, `teach` follows the same one. `ask`: may the reply
    end on a question? Not when the student has just said that they cannot answer one."""
    if trigger == "wrong_answer":
        again = tries > 1
        out = {"they": "gave a wrong answer" + (f", number {tries} on this step" if again else ""),
               "now": ("Say what this choice does. What was explained before did not help, so explain the idea in a way not used yet." if again else
                       "Say what their choice does on their list, why that is a problem here, and what the step has to bring about."),
               "ask": not again and not talk["lost"]}
        return _known(out, s, talk, None, solution)
    if trigger == "help":
        done = s.target in talk["jobs"]
        return _known({"they": "pressed the hint button" + (" again" if done else ""),
                       "now": ("Give a next hint that says something new: not what was said already." if done else
                               "Say where things stand on their list and what this step has to bring about."), "ask": not done}, s, talk, None, solution)
    r = r or Reading()
    first = next((k for k in ASKED if r.has(k) and not (k in ("confused", "unsure", "still_confused") and r.has("definition", "example", "plain"))), None)
    they, now, ask = ASKED.get(first or "", ("say something", "Answer what they say, in this exercise's terms.", True))
    more = [ASKED[k][0] for k in r.kinds if k in ASKED and k != first][:2]
    if first in ("answer_demand", "solution"):
        now = ("They have tried this step several times. Tell them that the card under the code can show the whole solution, worked through line by line, "
               "and explain what decides this step." if solution else
               "Do not pick it for them yet. Say so in half a sentence and without blame, then teach what decides it: where things stand and what the step has to "
               "bring about, or smaller_example.")
    out = {"they": they + (f" (and {', and '.join(more)})" if more else ""), "now": now, "ask": ask and not talk["lost"]}
    clear = [concepts.TOPICS[i].name for i in r.settled if i in concepts.TOPICS]
    if r.settled:
        out["they_have_got"] = (f"{', and '.join(clear)}" if clear else "what was explained last") + ": say so in a few words and do not explain it again"
    if r.on_their_own:
        out["they_want"] = "to work it out themselves: explain the idea and how to check, and name no option"
    if r.verdict:
        out["about_their_idea"] = {"right": "right", "wrong": "wrong", "asked": "they ask whether it is so, and it is not", "yes": "they ask whether it is so, and it is"}[r.verdict[0]] + f". What is so: {r.verdict[1]}"
    if board:
        out["about_their_idea"] = board
    if moved:
        out["tried_on_their_list"] = moved
    if idea:
        out["their_option"] = idea
    if how:
        out.update(now=HOW[how["method"]].format(name=concepts.TOPICS[how["topic"]].name), why_this_way=_why(how) + " Do not speak of this to them.",
                   **({"on_their_list": on_list} if on_list and how["method"] == "board" else {}),
                   ask=how["level"] == "light" or how["method"] == "example" and not talk["lost"])     # they can answer it from the list just shown
    return _known(out, s, talk, r, solution)


def _known(out: dict, s: Scene, talk: dict, r: Reading | None, solution: bool) -> dict:
    if talk.get("no_questions"):
        out.update(ask=False, they_said_before="no more questions: tell, do not ask")
    if s.phase != "done":
        out["step"] = {k: v for k, v in (("has_to", s.job), ("just_before_it_runs", s.before)) if v}
        if not out["step"]:
            out.pop("step")
    if talk["told"]:
        out["explained_already"] = [{"idea": e["idea"], "how": e["way"], **({"helped": e["helped"]} if e.get("helped") is not None else {})}
                                    for e in talk["told"][-6:]]
    if talk["open"] and talk["open"].get("about"):
        out["still_open"] = [concepts.TOPICS[i].name for i in talk["open"]["about"] if i in concepts.TOPICS]
    if solution:
        out["whole_solution"] = "can be opened by the student now (a card under the code)"
    return out


def notes(r: Reading | None, s: Scene, talk: dict, most: int = 2) -> list[dict]:
    """True words for the ideas in play, for the model to teach with."""
    ideas = list(dict.fromkeys([*in_play(r, talk, s), *s.ideas]))[:most]
    return [concepts.note(i) for i in ideas if i in concepts.TOPICS]


def one_example(line: "Line", r: Reading | None, s: Scene, talk: dict, how: dict | None = None) -> dict | None:
    """The one small list of this turn, run by the server: the model is shown it, its words are held
    against it, and it is the one the fallback shows (`line`). When the fallback shows none, the
    first that fits what they are about; none when the way chosen for them is another one."""
    if line.example or how and how["method"] != "example":
        return line.example
    ideas = dict.fromkeys([*in_play(r, talk, s), *s.ideas])
    return next((e for i in ideas if (e := concepts.example(i, s.avoid, s.open_lines, talk["examples"]))), None)


def taught_by(text: str, strategy: str | None, ideas: list[str], shows: dict) -> list[list[str]]:
    """What a line of the model's explained, for what comes after it: the ideas in play that it speaks of,
    and the small list whose steps are in it. In which way is read off the words that reached the
    student (delivery.explained), whatever she called it. Only what their own answer does is a matter of
    the strategy: that is no way to explain an idea (`METHODS`)."""
    spoken = ([i for i in ideas if i in concepts.about(text, 19)] or ideas[:1])[:2]
    listed = (shows.get("example") or {}).get("idea")
    if listed and listed not in spoken and delivery.explains(text, listed, "example", shows):
        spoken.append(listed)
    ways_ = {i: WAY_OF[delivery.explained(text, i, shows)] for i in spoken}
    return [[i, "board" if strategy in ("consequence", "brief_feedback") and w != "example" else w] for i, w in ways_.items()]


# ── the fallback's line ────────────────────────────────────────────────────────

LINE_KINDS = ("effect", "step", "lost", "solution", "video", "idea", "line", "claim", "understood", "definition", "why_wrong", "demand",
              "concept", "example", "back", "over", "held", "wait")


@dataclass(frozen=True)
class Line:
    """What Mira says without a model, and what it explained."""
    title: str
    text: str
    question: str | None = None
    what: tuple[tuple[str, str], ...] = ()           # (idea, way)
    kind: str = "step"
    job: bool = False                                # said what the step has to bring about
    video: bool = False                              # it speaks of the video that goes with it
    example: dict | None = None                      # the tiny list it showed (concepts.example)


# after several tries, on the turn the whole solution can be opened (solution.NOTE_BOTH takes its place
# when the answer for this one step opens with it)
OFFER = "If you would rather see it done, the card under the code can show the whole solution, worked through on your list."
# said before an explanation that follows one that did not help: never the same words twice in a row
ANOTHER = ("Thanks for saying so. Let’s look at it in another way.", "Still not clear, so that explanation was not the right one. Here is a different one.",
           "Let’s come at it from another side.", "Here is one more way to look at it.")


def next_way(talk: dict, ideas, s: Scene, prefer: str | None = None, only: bool = False) -> tuple[str, str] | None:
    """The first (idea, way) not used on this exercise yet: the ideas asked about, the ones next to
    them, then the step's own. An explanation that did not help is never the next one. `only`: the
    way preferred is taken for these ideas alone, never to show another one that way."""
    todo = list(dict.fromkeys([*ideas, *s.ideas, *(n for i in ideas for n in concepts.TOPICS[i].near)]))
    if prefer:                                          # another tiny list of the same idea is a new one too
        for idea in (ideas if only else todo):
            if prefer in concepts.ways(idea, s.open_lines, talk["examples"]) and (prefer == "example" or prefer not in used(talk, idea)) and (
                    idea != "node" or idea in ideas or idea in s.ideas[:1]):
                return idea, prefer
    for idea in todo:
        done = used(talk, idea)
        left = [w for w in concepts.ways(idea, s.open_lines, talk["examples"]) if w not in done]
        if left and (len(done) < 3 or idea == todo[-1]):
            return idea, left[0]
    return None


def _need(s: Scene) -> str | None:
    return f"{s.where} has to {s.job}." if s.job else None


def _now(s: Scene) -> str | None:
    if not s.before:
        return None
    return f"On your list, just before line {s.line + 1} runs, {s.before}." if s.line is not None else f"On your list, {s.before}."


def _fit(parts, most: int = MAX_TEXT) -> str:
    """As many of the parts as fit, the first ones first. A part of several lines stands alone. A
    sentence is said once, also when two parts have it."""
    out = ""
    for p in parts:
        if p and "\n" not in p:
            p = " ".join(x for x in re.split(r"(?<=[.!?])\s+", p) if x not in out)
        if not p:
            continue
        sep = "\n" if out and ("\n" in p or "\n" in out.rsplit("\n\n", 1)[-1]) else " " if out else ""
        if out and len(out) + len(p) + 1 > most:
            continue
        out += sep + p
    return out.strip()


def _explained(talk: dict, s: Scene, ideas, prefer: str | None = None, direct: bool = False,
               only: bool = False) -> tuple[str | None, tuple[tuple[str, str], ...], str | None]:
    """(text, what it was, its title) of the next thing to try. `direct`: they asked about it, so
    what it is comes first, in one sentence, whichever way it is shown after that."""
    got = next_way(talk, ideas, s, prefer, only)
    if got is None:
        return None, (), None
    idea, way = got
    title = {"example": "A tiny example", "picture": "Another way to see it", "contrast": "Two things that look alike"}.get(
        way, concepts.TOPICS[idea].name[0].upper() + concepts.TOPICS[idea].name[1:])
    text = _way(talk, s, idea, way)
    if direct and text and way in ("picture", "contrast"):
        text = f"{concepts.in_short(idea)} {text}"
    return text, ((idea, way),), title


def _way(talk: dict, s: Scene, idea: str, way: str) -> str | None:
    return concepts.explain(idea, way, s.avoid, s.open_lines, talk["examples"])


def _rest(s: Scene, talk: dict, solution: bool) -> str:
    """When every way was used up: say so, and what is there."""
    if solution:
        return ("I have explained this in every way I know. The card under the code can show you the whole solution, worked "
                "through line by line on your list. That is a good way to go on.")
    return "I have explained this in every way I know. The Animation button shows the whole operation, one change at a time."


def teach(trigger: str, r: Reading | None, s: Scene, talk: dict, *, pick: dict | None = None, priv: dict | None = None,
          prog: dict | None = None, video: dict | None = None, solution: bool = False, offered: bool = False, how: dict | None = None) -> Line:
    """The line a careful teacher with no model would say now. `video`: one goes with it (the card
    under her words), `solution`: the full solution can be opened, `offered`: that was said before,
    `how`: the way to explain it that was chosen from this learner's record."""
    if s.phase == "done":
        out = _over(r, s, talk, video)
    elif trigger == "wrong_answer":
        out = _after_wrong(s, talk, pick, priv, prog, video, solution, offered)
    elif trigger == "help":
        out = _step_help(s, talk, pick, priv, prog, solution)
    else:
        out = _answer(r or Reading(), s, talk, pick, priv, prog, video, solution, how)
    if r is not None and r.settled and trigger == "question" and out.kind != "wait":
        out = replace(out, text=f"Good, then that part is clear. {out.text}")
    if talk.get("no_questions"):                        # "stop asking me": she tells, and asks nothing
        out = replace(out, question=None)
    shown = next((concepts.example(i, s.avoid, s.open_lines, talk["examples"]) for i, w in out.what if w == "example"), None)
    return replace(out, video=bool(video) and _watch(video) in out.text, example=shown)


def _hunt_way(s: Scene) -> str:
    return ("To find the bug, run the code on your list by hand, one line at a time, and note where each name points after every "
            "line. The bug is the first line that does not do what the operation needs at that moment.")


def _after_wrong(s: Scene, talk: dict, pick, priv, prog, video, solution, offered=False) -> Line:
    e = effect(priv, prog, pick) or {"did": "", "why": ""}
    tries = ((prog or {}).get("wrong") or {}).get((pick or {}).get("target"), 1)
    need = _need(s)
    title = "Here’s what your answer does"
    if s.phase == "hunt":
        n = (pick or {}).get("line")
        title = f"Line {n + 1} is not the bug" if n is not None else "Not that line"
        need = _hunt_way(s) if s.target not in talk["jobs"] else None
    if tries <= 1 or not talk["told"]:
        ask, tell = _question(s.hint) if s.phase != "hunt" else (None, None)
        if s.phase == "order" and e["did"]:              # its hint names the same block again
            tell = None
        return Line(title, _fit([e["did"], e["why"], need, tell]), ask, ((s.ideas[0], "board"),), "effect", job=bool(need))
    if _same_again(prog, pick):
        e = {"did": f"That is the same choice as before, so the same thing happens. {e['did'] or e['why']}".strip(), "why": ""}
    more, what = _traced(s, talk, priv)
    if more is None:
        more, what, _ = _explained(talk, s, s.ideas[:2], "example" if tries == 2 else None, only=True)
    tail = None
    if video:
        tail = f"There is also a short video below. {_watch(video)}"
    elif solution:
        tail = ("The whole solution is still there, under the code." if offered else
                OFFER)
    text = _fit([e["did"], e["why"], need if s.target not in talk["jobs"] else None, more or _rest(s, talk, solution), tail if more else None])
    return Line(title, text, None, (*what, (s.ideas[0], "board")), "effect", job=bool(need))


def _same_again(prog: dict | None, pick: dict | None) -> bool:
    """Was this very answer given on this step before?"""
    rows = [p for p in (prog or {}).get("picks") or [] if p.get("target") == (pick or {}).get("target") and p.get("outcome") == "wrong"]
    return len(rows) > 1 and any(p.get("choice") == rows[-1].get("choice") and p.get("line") == rows[-1].get("line") for p in rows[:-1])


def _question(hint: str | None) -> tuple[str | None, str | None]:
    """An authored step hint as (question, sentence): some of them only say what to do."""
    h = (hint or "").strip()
    return (h, None) if h.endswith("?") else (None, h or None)


def _step_help(s: Scene, talk: dict, pick, priv, prog, solution) -> Line:
    """The hint button: where things stand and what the line is for, then one way after another."""
    if s.target not in talk["jobs"]:
        if s.phase == "hunt":
            return Line("How to look for it", _fit([_now(s), _hunt_way(s)]), None, (("order", "board"),), "step", job=True)
        if s.phase == "order":
            words = ("Each line works on what the lines before it left. Take the blocks one by one and ask: what does this line need to "
                     "be there already, and what does it make impossible afterwards?")
            ask, tell = _question(s.hint)
            return Line("How to find the order", _fit([words, f"Start here: {tell[0].lower() + tell[1:]}" if tell else None]), ask,
                        (("order", "board"),), "step", job=True)
        ask, tell = _question(s.hint)
        return Line("What this step is for", _fit([_now(s), _need(s), tell]), ask, ((s.ideas[0], "board"),), "step", job=True)
    text, what = _traced(s, talk, priv)
    if text:
        return Line("Your program, line by line", text, None, what, "step", job=True)
    more, what, title = _explained(talk, s, s.ideas[:2])
    if more is None:
        return Line("Where to go from here", _fit([_now(s), _need(s), _rest(s, talk, solution)]), None, (), "step", job=True)
    tail = "The card under the code can also show the whole solution now." if solution else _need(s) if len(more) < 420 else None
    return Line(title, _fit([more, tail]), None, what, "step")


def _focus(v: dict) -> str:
    f = (v.get("focus") or "").strip()
    return f if f.endswith((".", "?", "!")) else f + "."


def _watch(v: dict) -> str:
    """What to look at in it, in one sentence."""
    f = _focus(v)
    return f if f.lower().startswith("watch") else f"Watch for this: {f[0].lower() + f[1:]}"


def quiet(r: Reading, s: Scene) -> Line | None:
    """They want to go on alone, or say that they have got it: she steps back. No hint, nothing new
    about the exercise, no question, so this is no help either."""
    if s.phase == "done":
        return None
    if r.has("alone"):
        return Line("Your turn", "Go ahead. I’m here if you need me.", kind="wait")
    if r.has("chat"):
        return (Line("Until later", "That is fine. Your exercise stays here just as it is, and we go on when you are back.", kind="wait") if r.says else
                Line("Hi", "Hi! Take your time with this one, and ask me whenever something is unclear.", kind="wait"))
    if r.kinds == ("understood",) and not r.names:
        use = {"blank": f"Then use it in {s.where[0].lower() + s.where[1:]}. Whatever you choose is run on your list at once.",
               "fix": "Then use it to repair the line. Whatever you choose is run on your list at once.",
               "hunt": "Then look for the line with it. Click the one you think it is, and it is checked at once.",
               "order": "Then put the lines in order with it. Your order is run on your list at once."}[s.phase]
        return Line("Good", use, kind="understood")
    return None


def _still_there(r: Reading, s: Scene, priv, prog, pick) -> str | None:
    """"Did I lose node 7?": looked up on their list as it stands now, just before the step on screen."""
    if r.still_there is None or s.operation == "mergeSortedLists" or not priv:
        return None
    if s.phase == "hunt" and r.still_there == "all":
        return _whole_run(priv)                         # nothing runs on the board while they look for it: what the program leaves
    was = _board_now(priv, prog, s) if s.line is not None else None
    if not was:
        return None
    met, _ = concepts.walk(was)
    e = effect(priv, prog, pick) if pick else None
    if r.still_there == "all":
        gone = [v for v in baseline.board(priv["question"]).values if v not in met]
        now = (f"Right now a walk from `head` does not meet {concepts._names([str(x) for x in gone])}." if gone else
               f"Right now nothing is lost: walk from `head` and you meet {', then '.join(str(x) for x in met) or 'NULL at once, as the list is empty'}.")
        return f"{_fit([e['did'], e['why']])} That choice did not stay. {now}" if e and (e["did"] or e["why"]) else now
    if r.still_there not in [n["value"] for n in was["nodes"]]:
        return None
    if e and r.still_there in met and re.search(rf"(?<!\d){r.still_there}(?!\d)[^.]*\bout of reach\b", e.get("why") or ""):
        return f"With your last try, yes. {_fit([e['did'], e['why']])} That choice did not stay, so right now {r.still_there} is still in your list."
    if r.still_there in met:
        walked = ", then ".join(str(x) for x in met[:met.index(r.still_there) + 1])
        now = f"No. At this moment {r.still_there} is still in your list: walk from `head` and you meet {walked}."
    else:
        now = f"At this moment a walk from `head` does not meet {r.still_there}."
    return now


def _answer(r: Reading, s: Scene, talk: dict, pick, priv, prog, video, solution, how: dict | None = None) -> Line:
    """A typed message. What they asked comes first; the step comes after it, once."""
    ideas = in_play(r, talk, s)
    need = _need(s) if s.target not in talk["jobs"] else None
    lost = r.has("confused", "still_confused", "unsure")
    again = lost and talk["rounds"] > 0
    way = "example" if r.has("example") else "picture" if r.has("plain") else None
    both = {"pointer", "link"} <= set(r.topics)

    if r.has("solution") and solution or r.has("answer_demand") and solution:
        e = effect(priv, prog, pick) or {"did": "", "why": ""}
        return Line("You can see it worked out", _fit([
            "You have tried this step several times, so that is fair. The card under the code can show the whole solution, worked "
            "through line by line on your list.", e["did"], e["why"], _need(s)]), None, ((s.ideas[0], "board"),), "solution", job=True)

    if r.has("back"):
        return _back(s, talk, pick, priv, prog)

    if r.has("video", "video_broken", "no_video"):
        text, what, _ = _explained(talk, s, ideas, None)
        if video and r.has("video"):
            lead = "Here it is again." if video["id"] in (talk["videos"] or []) else "Here is another one, below." if talk["videos"] else "Yes, there is one below."
            return Line("A video that may help", _fit([f"{lead} {_watch(video)}",
                                                       "Your exercise stays here, just as it is.", text or _need(s)]), None, what, "video")
        lead = ("Then we do it without the video." if r.has("video_broken") else "Then let’s do it here." if r.has("no_video") else
                "I have no other video for this, so let me show it here.")
        return Line("Without a video", _fit([lead, text or _rest(s, talk, solution), need]), None, what, "video", job=bool(need))

    tail = f"The video below may help too. {_watch(video)}" if video else None

    if how:                                              # chosen for a message that asks what the idea is, and nothing else
        out = _as_chosen(how, s, talk, priv, prog, need, tail, lost)
        if out is not None:
            return out

    if r.has("animation"):
        return Line("The animation", _fit(["The Animation button shows the whole operation on a list, one change at a time. Watch which arrow or name changes at every "
                                           "step, and what still leads to the rest of the list.", _need(s), tail]), None, (), "step", job=True)

    tried = if_moved(priv, prog, s, r.if_moved, r.wonders)
    if tried and not lost and not r.verdict and not r.has("definition", "example"):
        how = "That is also how to check a line yourself: walk from every name and see which nodes you still meet."
        return Line("What would happen", _fit([tried, how, need, tail]), None, (("reach", "board"),), "idea", job=bool(need))
    there = _still_there(r, s, priv, prog, pick)
    if there:
        how = "To check it yourself at any moment, walk from `head`, one arrow at a time, and see whether you meet it."
        return Line("Still there?", _fit([there, how, need, tail]), None, (("reach", "words"),), "idea", job=bool(need))
    seen, both_there = _on_board(priv, prog, s, r.says), _same_there(priv, prog, s, r.same)
    if (seen or both_there) and not lost:
        so, there = (seen[0], _now(s)) if seen else both_there
        return Line("That’s right" if so else "Look at the board once more", _fit(["Yes, that is right." if so else "Not quite.", there, need if so else _need(s), tail]),
                    None, ((s.ideas[0], "board"),), "claim", job=bool(need))

    if r.proposes and not r.verdict and not lost and not r.has("definition", "example"):
        out = _their_idea(r, s, priv, prog, need, tail)
        if out is not None:
            return out
    if r.line and s.phase == "hunt" and not lost:
        did = what_line_does(priv, r.line - 1)
        if did:
            return Line(f"What line {r.line} does", _fit([did, "Is that what the operation needs at that moment? If you think it is not, click the line: it is "
                                                         "checked at once.", tail]), None, (("order", "board"),), "line")

    if r.verdict:
        side, so, idea = r.verdict
        lead = {"right": "Yes, that is right.", "wrong": "Not quite, and it is a very common mix-up.", "asked": "No.", "yes": "Yes, that is so."}[side]
        more = None
        what: tuple = ((idea, "fact"),)
        moved = if_moved(priv, prog, s, r.if_moved)
        if side not in ("right", "yes"):
            pref = "example" if way or "example" not in used(talk, idea) else None
            more, w, _ = _explained(talk, s, [idea], pref, only=not way)
            what = (*what, *w)
        title = {"right": "That’s right", "wrong": "What gets mixed up here", "asked": "About your question", "yes": "That’s right"}[side]
        here = concepts.job(s.operation, s.line) if s.line is not None else None
        fits = bool(here) and bool(({idea, *concepts.TOPICS[idea].near} - {"link"} | {idea}) & set(here[1]))      # is it what this very line is about?
        use = f"That is what line {s.line + 1} is for: it has to {s.job}." if fits and side in ("right", "yes") else need if side in ("right", "yes") else None
        return Line(title, _fit([lead, so, moved, more, use, tail]), None, what, "claim",
                    job=side in ("right", "yes") and bool(need))

    if r.has("understood") and not lost and not r.has("definition", "example", "plain", "concept", "why_wrong"):
        step_back = quiet(Reading(("understood",)), s)
        return replace(step_back, text=_fit([need, step_back.text]), job=bool(need))

    if r.has("definition") and (not again or any("words" not in used(talk, t) for t in r.topics[:2])):
        parts, what = [], []
        for n in r.asks_name:
            idea = next(iter(concepts.about(n)), s.ideas[0])
            if f"name {n}" not in used(talk, idea):
                parts.append(concepts.NAMES[n])
                what.append((idea, f"name {n}"))
        for t in () if parts and not _apart(r) else r.topics[:2]:
            w = "words" if "words" not in used(talk, t) else next((x for x in concepts.ways(t, s.open_lines, talk["examples"]) if x not in used(talk, t)), None)
            if w:
                parts.append((f"{concepts.in_short(t)} " if w != "words" else "") + (_way(talk, s, t, w) or ""))
                what.append((t, w))
        if parts:
            title = f"what `{r.asks_name[0]}` stands for" if what[0][1].startswith("name ") else concepts.TOPICS[r.topics[0]].name
            return Line(title[0].upper() + title[1:], _fit([*parts, _now(s) if len(parts) == 1 or not need else None, need, tail]), None, tuple(what), "definition", job=bool(need))

    if r.has("why_wrong") and pick:
        e = effect(priv, prog, pick)
        if e and (e["did"] or e["why"]):
            not_yet = "Not yet." if r.has("claim") else None             # "am I right?"
            more, what, _ = _explained(talk, s, s.ideas[:1]) if s.target in talk["jobs"] or s.phase == "order" else (None, (), None)
            if more and _just_told(talk, s):            # they have read what it does: the idea first, then it once more in short
                tie = f"Here that is {s.where[0].lower() + s.where[1:]}: it has to {s.job}." if s.job else None
                return Line("Why it does not work", _fit([not_yet, more, tie, e["did"] or e["why"], e["why"] if e["did"] and s.phase == "order" else None, tail]), None, (*what, (s.ideas[0], "board")), "why_wrong", job=True)
            return Line("Why it does not work", _fit([not_yet, e["did"], e["why"], _need(s), more, tail]), None, (*what, (s.ideas[0], "board")), "why_wrong", job=True)

    if r.has("answer_demand", "solution"):
        lead = "I won’t pick it for you yet, but I can show you what decides it."
        e = effect(priv, prog, pick) if pick else None
        text, what = _traced(s, talk, priv) if s.phase == "hunt" and s.target in talk["jobs"] else (None, ())
        if text:
            return Line("Your program, line by line", _fit(["I won’t point at the line for you yet, but this shows where to look.", text, tail]), None,
                        what, "demand", job=True)
        if s.phase == "hunt":
            return Line("What decides it", _fit([lead, _hunt_way(s), (e or {}).get("did"), tail]), None, (("order", "board"),), "demand", job=True)
        if s.phase == "order":
            more, what, _ = _explained(talk, s, s.ideas[:2])
            return Line("What decides it", _fit([lead, (e or {}).get("did"), (e or {}).get("why"), more, tail]), None, what, "demand")
        if talk["demands"] > 1 and s.target in talk["jobs"]:           # asked again: another way in, not the same words
            more, what, _ = _explained(talk, s, s.ideas[:2], "example", only=True)
            return Line("Another way to decide it", _fit(["I still won’t pick it for you, but here is another way to decide it.", more or _now(s),
                                                          f"Here that is line {s.line + 1}: it has to {s.job}." if s.job else None,
                                                          "Or try one: it is run on your list at once, and I’ll tell you what it does.", tail]), None,
                        (*what, (s.ideas[0], "board")), "demand", job=True)
        more, what, _ = _explained(talk, s, s.ideas[:1], "example") if talk["demands"] > 1 else (None, (), None)
        return Line("What decides it", _fit([lead, _now(s), _need(s), (e or {}).get("did"),
                                             more or "So ask of every option: after this line, is that done?", tail]), None,
                    (*what, (s.ideas[0], "board")), "demand", job=True)

    if both and not way and "contrast" not in used(talk, "pointer") and not again:
        return Line("Two things that look alike", _fit([concepts.TOPICS["pointer"].contrast, _now(s), need, tail]), None,
                    (("pointer", "contrast"),), "concept", job=bool(need))

    if r.has("claim") and not r.topics and not lost:
        e = effect(priv, prog, pick) if pick else None
        return Line("Check it on your list", _fit(["I cannot tell from here whether all of that is right, but you can check it:",
                                                   _now(s), _need(s) or _hunt_way(s), (e or {}).get("did")]), None, ((s.ideas[0], "board"),), "claim", job=True)

    if lost and not talk["rounds"] and not way and s.target not in talk["jobs"]:
        lead = "That is fine. Let’s make it smaller." if r.has("unsure") else "Let’s take it in smaller pieces."
        text, what, _ = _explained(talk, s, ideas) if r.topics else (None, (), None)
        if s.phase == "hunt":
            return Line("One line at a time", _fit([lead, text, _now(s), _hunt_way(s)]), None, (*what, ("order", "board")), "lost", job=True)
        if s.phase == "order":
            first = _step_help(s, talk, pick, priv, prog, solution)
            return replace(first, title="One line at a time", text=_fit([lead, text, first.text]), kind="lost", what=(*what, *first.what))
        ask, tell = _question(s.hint)
        return Line("One small step", _fit([lead, text, _now(s), _need(s), tell]), None if text else ask, (*what, (s.ideas[0], "board")), "lost", job=True)

    moved = tried
    asked_about = (talk["open"] or {}).get("about") if lost else None           # still about what they asked: another way to see that, not the program
    if not r.topics and not asked_about and not r.has("plain", "example") and (lost or s.target in talk["jobs"]):       # looking for a bug and lost: the run itself is the next help
        text, what = _traced(s, talk, priv)
        if text:
            lead = ANOTHER[min(talk["lost"], len(ANOTHER)) - 1] if again else None
            return Line("Your program, line by line", _fit([lead, text, tail]), None, what, "lost" if lost else "step", job=True)
    text, what, title = _explained(talk, s, ideas, way, direct=(r.has("concept") or way == "picture") and not again)
    if text is None:
        return Line("Where to go from here", _fit([_now(s), _need(s), _rest(s, talk, solution), tail]), None, (), "lost", job=True)
    lead = None
    if again:
        lead = ANOTHER[min(talk["lost"], len(ANOTHER)) - 1]
    elif r.has("claim"):
        lead = "Check your idea against this:"
    kind = "lost" if lost else "example" if way == "example" else "concept" if r.has("concept", "recall") else "step"
    if kind == "step" and not r.topics and s.target not in talk["jobs"]:
        return _step_help(s, talk, pick, priv, prog, solution)
    card = "The card under the code can also show the whole solution now." if solution and lost else None
    here = _now(s) if r.names and not way and len(text) < 420 else None         # they named something on their board
    if s.mistake and what and what[0] == (s.mistake, "example"):                # the small list, then what their own line is there for
        need = _need(s)
    elif need is None and s.job and what and what[0][1] in ("picture", "contrast") and len(text) < 420:       # a picture is tied to the step it is for
        here = " ".join(x for x in (here, f"Here that is line {s.line + 1}: it has to {s.job}.") if x)
    return Line(title, _fit([lead, moved, text, here, need, tail or card]), None, what, kind, job=bool(need))


def _apart(r: Reading) -> bool:
    """Does it ask about more than the name itself ("what is a node, and what is curr")?"""
    own = {t for n in r.asks_name for t in concepts.about(n)}
    return bool(set(r.topics) - own)


def _just_told(talk: dict, s: Scene) -> bool:
    """Was the last thing on this step what their answer does?"""
    e = next((e for e in reversed(talk["log"]) if e.get("who") == "mira" and e.get("step") == s.target), None)
    return bool(e) and any(w == "board" for _, w in e.get("ways") or [])


def _board_now(priv: dict, prog: dict, s: Scene) -> dict | None:
    """Their list just before the line on screen runs."""
    lines, solved = list(priv["question"]["pseudocode"]), (prog or {}).get("solved") or {}
    for sid, slot in (priv.get("slots") or {}).items():
        lines[slot["line"]] = lines[slot["line"]].replace("___", (solved.get(sid) or {}).get("text") or "___", 1)
    return _frame_before(priv, prog, s.line, lines)


def _on_board(priv: dict, prog: dict, s: Scene, says: tuple[str, object] | None) -> tuple[bool, str] | None:
    """"So head is NULL now?": looked up on their list, just before the line on screen runs.
    (is it so, what stands there), None when the name is not on the board yet."""
    if not says or s.phase not in ("blank", "fix") or s.line is None or not priv:
        return None
    was = _board_now(priv, prog, s)
    if not was or says[0] not in was["pointers"]:
        return None
    value = {n["id"]: n["value"] for n in was["nodes"]}.get(was["pointers"][says[0]])
    return value == says[1], concepts.place(value)


def _same_there(priv: dict, prog: dict, s: Scene, same: tuple[str, str, str, bool] | None) -> tuple[bool, str] | None:
    """"I thought head.next was the new node": both are looked up on their list, just before the line
    on screen runs. Nothing is said where the sentence may be their answer for this very line: then it
    is not about the board but about what they would choose."""
    if not same or s.phase not in ("blank", "fix") or s.line is None or not priv:
        return None
    was = _board_now(priv, prog, s)
    if not was:
        return None
    nodes = {n["id"]: n for n in was["nodes"]}
    old = {n["value"] for n in priv["question"]["initialNodes"]}

    def at(what: str) -> tuple[bool, str | None]:           # (is there such a place, the node there)
        if what == "NULL":
            return True, None
        if what == "the new node":
            new = was["pointers"].get("newNode") or next((n for n in nodes if nodes[n]["value"] not in old), None)
            return new is not None, new
        if what.startswith("the "):
            row, n = [], was["pointers"].get("head")
            while n in nodes and n not in row:
                row.append(n)
                n = nodes[n]["next"]
            if n is not None or not row:
                return False, None                          # a loop, or no list: there is no last one
            i = {"the first node": 0, "the list": 0, "the second node": 1, "the last node": len(row) - 1}[what]
            return i < len(row), row[i] if i < len(row) else None
        name, *steps = what.split(".")
        if name not in was["pointers"]:
            return False, None
        n = was["pointers"][name]
        for _ in steps:
            if n not in nodes:
                return False, None
            n = nodes[n]["next"]
        return True, n

    one, how, other, now = same
    (ok, a), (there, b) = at(one), at(other)
    arrow = how == "arrow" or how == "either" and not (there and a == b)
    if not ok or arrow and a not in nodes:
        return None
    first = a
    a = nodes[a]["next"] if arrow else a
    right = there and a == b
    mine = answer_of(priv, s.target) or ""
    if not right and not now and mine in [{"the new node": "newNode"}.get(x, x) for x in (one, other)] or any("." in x and x in mine for x in (one, other)):
        return None                                         # an arrow that is this line's answer is not spoken of either way

    def value(n) -> str:
        return concepts.place(nodes[n]["value"] if n in nodes else None)

    def is_(what: str, n) -> str:
        if what == "the list":
            return f"the list begins at {value(n)}"
        return f"{what} is {value(n)}" if what.startswith("the ") else f"`{what}` {'is' if '.' in what or n not in nodes else 'points to'} {value(n)}"
    said = f"the arrow out of {value(first)} leads to {value(a)}" if arrow else is_(one, a)
    if other == "NULL":
        rest = None
    elif right:
        rest = "that is where the list begins" if other == "the list" else f"that is {other}" if other.startswith("the ") else f"`{other}` leads there too"
    elif there:
        rest = is_(other, b)
    else:
        rest = "there is no new node yet, because no line has made one" if other in ("the new node", "newNode") else None
    return right, f"On your list, just before line {s.line + 1} runs, {said}{', and ' + rest if rest else ''}."


def returning(s: Scene, talk: dict, pick: dict | None = None, priv: dict | None = None, prog: dict | None = None) -> Line | None:
    """They open the exercise again after a break. Only what was said before it: a new hint here would
    be help nobody asked for. None when nothing was."""
    return _back(s, talk, pick, priv, prog, more=s.target in talk["jobs"]) if talk["log"] and s.phase != "done" else None


def _back(s: Scene, talk: dict, pick, priv, prog, more: bool = True) -> Line:
    """They come back: where things stand, what they tried, what was explained."""
    at = {"hunt": "You are looking for the line with the bug.", "order": "You are putting the lines in order.",
          "fix": f"You found the bug in line {(s.line or 0) + 1} and are choosing the repair.", "blank": f"You are at line {(s.line or 0) + 1}."}[s.phase]
    e = effect(priv, prog, pick) if pick and s.phase != "hunt" else None
    names = list(dict.fromkeys(concepts.TOPICS[x["idea"]].name for x in reversed(talk["told"]) if x["way"] != "board" and x["idea"] in concepts.TOPICS))[:1]
    seen = f"Before that we looked at {names[0]}." if names else None
    tried = (e or {}).get("did") or (e or {}).get("why")
    said = (f"You tried line {pick['line'] + 1}, and that is not the bug." if s.phase == "hunt" and pick and pick.get("line") is not None else
            f"Your last try: {tried[0].lower() + tried[1:] if tried.startswith(('With ', 'In ')) else tried}" if tried else None)
    go = _need(s) or (("Go on line by line, and note where each name points after it." if s.target in talk["jobs"] else _hunt_way(s)) if s.phase == "hunt" else None)
    go = go if more else None
    return Line("Where we were", _fit([f"Welcome back. {at}", said, seen, go]), None, ((s.ideas[0], "board"),), "back", job=True)


def answer_of(priv: dict, target: str | None) -> str | None:
    """The option that is right for this step (server-only)."""
    return priv["slots"][target]["answer_text"] if target in (priv.get("slots") or {}) else priv.get("fix_text") if target == "fix" else None


def _their_idea(r: Reading, s: Scene, priv: dict, prog: dict, need: str | None, tail: str | None) -> Line | None:
    """They speak of choosing one option. A wrong one is run like any answer. A right one is said to be
    right when they gave a reason for it; otherwise the board says it, not Mira."""
    answer = answer_of(priv, s.target)
    if answer is None:
        return None
    if r.proposes != answer:
        e = effect(priv, prog, {"target": s.target, "choice": r.proposes})
        if not e or not (e["did"] or e["why"]):
            return None
        lead = "Let’s try your idea on your list." if r.has("claim") else None
        return Line("Your idea, run on your list", _fit([lead, e["did"], e["why"], _need(s), tail]), None, ((s.ideas[0], "board"),), "idea", job=True)
    if r.has("claim") and r.reasoned:
        did = _with_it(priv, prog, s)
        return Line("That’s right", _fit(["Yes, that works here.", did, need, "Choose it on the board and go on."]), None,
                    ((s.ideas[0], "board"),), "idea", job=True)
    return Line("Try it on the board", _fit(["You can find out at once: every choice you make is run on your list.",
                                             "To decide before you click, look at what the step is for.", _now(s), _need(s), tail]),
                None, ((s.ideas[0], "board"),), "idea", job=True)


def _with_it(priv: dict, prog: dict, s: Scene) -> str | None:
    answer = answer_of(priv, s.target)
    try:
        lines = baseline.program(priv, s.target, answer or "")
        did, bad, _ = _moment(s.operation, lines, s.line, baseline.board(priv["question"])) if lines and s.line is not None else (None, "x", None)
    except Exception:   # noqa: BLE001 - a teaching aid
        return None
    return f"When line {s.line + 1} runs with it, {did}." if did and not bad else None


def what_line_does(priv: dict, i: int) -> str | None:
    """What one line of the program on the board does on their list, in the same words whether it is
    the bug or not."""
    code = list(priv["question"]["pseudocode"])
    if not 0 <= i < len(code):
        return None
    try:
        did, bad, _ = _moment(priv["operation"], code, i, baseline.board(priv["question"]))
    except Exception:   # noqa: BLE001 - a teaching aid
        return None
    if bad:
        return f"When line {i + 1} runs on your list, the program stops there: {bad}."
    return f"When line {i + 1} runs on your list, {did}." if did else f"The program does not reach line {i + 1} on your list."


def trace(priv: dict) -> list[str]:
    """The program on the board run on their list, one sentence a line, up to where it stops. The same
    words for every line: it does not say which one is the bug."""
    code, op, inst = list(priv["question"]["pseudocode"]), priv["operation"], baseline.board(priv["question"])
    out = []
    for i in range(len(code)):
        try:
            did, bad, _ = _moment(op, code, i, inst)
        except Exception:   # noqa: BLE001 - a teaching aid
            return []
        out.append(bad and f"the program stops here: {bad}" or did or "not reached on your list")
        if bad:
            break
    return out


def _trace_text(priv: dict) -> str | None:
    rows = trace(priv)
    if not rows:
        return None
    said = "\n".join(f"{i}. {t[0].upper() + t[1:]}." for i, t in enumerate(rows, 1))
    end = _whole_run(priv)
    return (f"Here is the program, run on your list, one line at a time.\n{said}\n{end + ' ' if end else ''}Follow it with your finger, and stop "
            "where something happens that does not fit any more.")


def _whole_run(priv: dict) -> str | None:
    """How the program with the bug ends, against what it should do."""
    op, code, inst = priv["operation"], list(priv["question"]["pseudocode"]), baseline.board(priv["question"])
    try:
        ok, what = baseline._what(op, code, inst, "line")
        goal = _goal(op, inst)
        if not ok and what.startswith(("crashes", "never stops", "cannot run")):        # the last line of the run says it
            return f"The goal is {goal}." if goal else None
        if not ok:
            return f"In the end the program {_plainly(what)}." + (f" The goal is {goal}." if goal else "")
        for other in sorted(baseline.iq.boards(op), key=lambda b: len(b.values) + len(b.l2 or ())):
            fine, said = baseline._what(op, code, other, "line")
            if not fine:
                return f"On this list it happens to come out right. On {baseline._board_words(op, other)} the program {_plainly(said)}."
    except Exception:   # noqa: BLE001 - a teaching aid
        return None
    return None


def _traced(s: Scene, talk: dict, priv: dict | None) -> tuple[str | None, tuple]:
    """While they look for a bug: the run of the whole program, once."""
    if s.phase != "hunt" or not priv or "trace" in used(talk, "order"):
        return None, ()
    text = _trace_text(priv)
    return text, ((("order", "trace"),) if text else ())


def _over(r: Reading | None, s: Scene, talk: dict, video) -> Line:
    """The question is finished and its answer is on screen."""
    r = r or Reading()
    if r.has("video") and video:
        return Line("A video about this", _fit([f"Yes, there is one below. {_watch(video)}"]), None, (), "video")
    if r.verdict:
        side, so, idea = r.verdict
        return Line("That’s right" if side in ("right", "yes") else "About your question",
                    _fit([{"right": "Yes, that is right.", "wrong": "Not quite.", "asked": "No.", "yes": "Yes, that is so."}[side], so]),
                    None, ((idea, "fact"),), "claim")
    if r.topics and r.has("concept", "definition") and not r.has("example", "confused", "still_confused"):       # asked outright: said outright
        idea = r.topics[0]
        more = next((w for w in ("contrast", "picture") if w not in used(talk, idea)), None)
        return Line(concepts.TOPICS[idea].name[0].upper() + concepts.TOPICS[idea].name[1:],
                    _fit([concepts.TOPICS[idea].words, _way(talk, s, idea, more) if more else None]), None, ((idea, "words"),), "over")
    text, what, title = _explained(talk, s, list(r.topics) or list(s.ideas[:2]), "example" if r.has("example") else None)
    if text is None:
        text, title = "Everything about this exercise is on screen now: the finished code, and why each line stands where it does.", "It is all on screen"
    return Line(title, text, None, what, "over")
