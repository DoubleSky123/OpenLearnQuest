"""What must not be said about linked lists, whoever says it (used on Mira's own lines, delivery.check).

concepts.TOPICS holds what is so. Here is what that rules out, in the words somebody would say it in. Only
explicit statements about lists in general are caught, one sentence at a time: what `contradicts` lets
through is not proved true. No other module of the package is needed to read a line.
"""
from __future__ import annotations

import re

# What the ideas of the catalog rule out, in the words somebody would say it in: (idea, pattern, how). Said of lists in
# general, so a sentence about one list ("8 is the last node") is never one of these. A sentence that denies it is
# fine ("NULL is not a node"). how: "!" it is false as it stands, denial and all ("the order does not matter"),
# "o" the idea's name need not be what the sentence is about, "<" only a denial in front of it counts, "~x" not when x is in the sentence too.
_ADV = r"(?:(?:also|just|really|simply|actually|basically|only|still|then|always|now|already|itself|themselves|even|in fact|of course|automatically|finally|safely)\s+)*"
_PTR = r"(?:head|curr|temp|prev|slow|fast|newnode|dummy|[pqstf])"
_KIND = r"(?:(?:real|normal|new|special|empty|ordinary|regular|last|final|first|next|extra|further|second|separate|small|invisible|kind of|sort of)\s+)*"
_ONE_MORE = rf"(?:(?:a|an|another|one more|yet another|one)\s+){_KIND}(?:node|box)\b(?![’'])"
_A_NODE = rf"(?:(?:a|an|another|one more|yet another|one|the)\s+){_KIND}(?:node|box)\b(?![’'])"
_VALUE = r"(?:(?:the|a|an|its|their|some|own|one|first|last|same)\s+)*(?:values?|numbers?|data)\b"
_EACH_TIME = r"\b(?:if|when|once|whenever|as soon as|every time|each time)"
_NO_WAY_TO = (r"(?:(?:nothing|nobody|no (?:name|arrow|one|pointer)s?)\s+(?:in the list\s+|still\s+|any ?more\s+)*(?:points?|leads?)\s+(?:to\b|there\b)|\bout of reach\b|\bunreachable\b|"
              r"\b(?:cannot|can[’']?t|can no longer|not|never|no longer)\s+(?:be\s+)?reach(?:ed|able)?\b)")
_DELETED = r"(?:deleted|freed|erased|destroyed|given back|(?:gone|removed|erased|deleted) from (?:the )?memory)\b"
_NEXT = r"(?:nextarrow|·next)"
# what a wrong choice makes the program do is no statement about lists: "here `fast` takes one step at a time"
_ITS_RUN = r"~\b(?:here|if|your|you\s+(?:chose|picked|put|return)|(?:this|that|the\s+wrong)\s+(?:line|way|choice|option|version|program|order)|would|returns?|returning)\b"
_FALSE = [(t, re.compile(rx, re.I), how) for t, rx, how in (
    ("null", rf"\bnull\s+{_ADV}(?:is|was|counts as|acts as|works as|behaves like|becomes)\s+{_ADV}{_A_NODE}", ""),
    ("null", rf"\bnull\s+(?:represents|stands for|refers to)\s+{_ONE_MORE}", ""),
    ("null", rf"\bnull\s*,?\s+which\s+is\s+{_ADV}{_ONE_MORE}|\bnull\s*[,:(]\s*(?:just\s+|simply\s+)?(?:another|one more)\s+{_KIND}(?:node|box)\b|"
             rf"\b(?:another|one more)\s+{_KIND}(?:node|box)\s*[,:(]?\s*(?:called\s+|named\s+)?null\b", "o"),
    ("null", r"\b(?:a|the|this|that|another)\s+null\s+(?:node|box)\b|\b(?:node|box)\s+(?:is\s+)?(?:called|named)\s+null\b", "o"),
    ("null", rf"\b(?:treat|think of|see|regard|picture|imagine|count)\s+null\s+as\s+{_ADV}{_A_NODE}", "o"),
    ("null", rf"\b(?:last|final|end)\s+(?:node|box)\s+(?:(?:of|in|on)\s+(?:the|a|your|this|every)\s+(?:linked\s+)?list\s+)?is\s+{_ADV}null\b", ""),
    ("null", rf"\bnull\s+{_ADV}(?:has|holds?|stores?|contains?|carries)\s+{_ADV}(?:(?:a|an|its|the|one|some)\s+)+(?:own\s+)?(?:values?|numbers?|arrows?)\b|\bnull[’']s\s+(?:arrow|value|number)\b", ""),
    ("null", r"\b(?:arrow|link)\s+(?:out of|from|of|in)\s+null\s+(?:leads?|points?|goes)\b", ""),
    ("null", r"\b(?:after|behind)\s+null\s+(?:comes?|is|follows?|stands?|there is)\s+(?!no\b|nothing\b)|\b(?:node|box)\s+(?:comes\s+|stands\s+|is\s+)?(?:after|behind)\s+null\b", "o"),
    ("null", rf"\bnull\s+{_ADV}(?:is|means|equals|=)\s+{_ADV}(?:(?:the|a|same as|equal to|same thing as)\s+)*(?:number|0|zero)\b", ""),
    ("null", rf"\b(?:setting|pointing|putting|sending|giving|turning|changing)\b[^,?!]{{0,45}}?\bnull\s+{_ADV}(?:delet|eras|destroy|free)\w*|\bnull\s+{_ADV}(?:deletes|erases|destroys|frees)\b", ""),
    ("null", rf"\b(?:if|when|once|as soon as)\b[^?!]{{0,50}}?\bnull\b[^?!]{{0,40}}?\b(?:is|are|gets?)\s+{_ADV}(?:deleted|erased|destroyed|freed)\b", "o"),
    ("pointer", rf"\bpointer\s+{_ADV}is\s+{_ADV}{_A_NODE}|\bpointers\s+{_ADV}are\s+{_ADV}{_KIND}(?:nodes|boxes)\b|\b(?:curr|temp|prev|slow|fast|[pq])\s+{_ADV}is\s+{_ADV}{_ONE_MORE}", ""),
    ("pointer", rf"\b(?:pointers?|{_PTR})\s+{_ADV}(?:stores?|holds?|contains?|keeps?|has|have)\s+{_ADV}{_VALUE}", "~\\b(?:dummy|same)\\b"),
    ("pointer", rf"\b(?:values?|numbers?)\s+(?:is|are)\s+(?:(?:stored|kept|held)\s+)?(?:in|inside)\s+(?:the\s+)?(?:pointer|name|head|curr|temp|prev)\b(?!·)", ""),
    ("pointer", rf"\b(?:mov|reassign)\w*\s+(?:(?:the|a|that|one|this)\s+)?(?:pointer|name|{_PTR})\s+{_ADV}(?:chang|mov|affect|alter|redirect|turn|updat|drag)\w*\s+(?:(?:the|an|any|all|its|every|first|next)\s+)*(?:arrows?|links?|nodes?|box(?:es)?)\b", ""),
    ("pointer", rf"{_EACH_TIME}\s+(?:(?:you|we)\s+move\s+)?(?:(?:the|a)\s+)?(?:pointer|name|{_PTR})(?:\s+(?:moves|is moved))?\s*,?\s*(?:then\s+)?(?:the|all|its|every)\s+(?:(?:first|second|next|whole)\s+)?"
                rf"(?:arrows?|links?|nodes?|box(?:es)?)\b(?:\s+(?:between|of|in)\s+the\s+\w+)?\s+{_ADV}(?:moves?|follows?)\b", ""),
    ("pointer", rf"\b(?:pointers?|names?|{_PTR})\b[^?!]{{0,30}}?,\s*(?:so\s+|and\s+)?it\s+{_ADV}(?:stores?|holds?|contains?|keeps?|has)\s+{_ADV}{_VALUE}", ""),
    ("pointer", rf"{_EACH_TIME}\s+(?:you|we)\s+move\s+(?:(?:the|a|one)\s+)?(?:pointer|name|{_PTR})\b[^,?!]{{0,40}}?,\s*(?:(?:the|all|its|every)\s+)+(?:arrows?|links?)\b[^?!]{{0,25}}?\b(?:chang|mov|follow)\w*", ""),
    ("pointer", rf"(?<![·\w])(?:{_PTR})\s*=\s*[\w·]+\s+{_ADV}changes\s+(?:the|an|that|its)\s+(?:arrow|link)\b", "o"),
    ("link", rf"(?:{_NEXT}|\b(?:every|each|a)\s+node[’']s\s+(?:nextarrow|arrow)|\bevery\s+arrow|\bthe\s+arrow\s+(?:of|in)\s+(?:a|every|each)\s+node)\s+{_ADV}(?:points?|leads?|goes)\s+{_ADV}(?:back\s+)?to\s+the\s+(?:(?:node|one)\s+(?:that\s+(?:came|comes|stands|is)\s+)?before|previous)\b", "~\\b(?:now|revers\\w*|turn\\w*|flip\\w*|after|line)\\b"),
    ("link", rf"\bwhat\s+{_NEXT}\s+(?:stores|holds|contains|has)\s+is\s+[^,?!]{{0,40}}?\b(?:number|value|data)\b", "o"),
    ("link", rf"\b(?:arrows?|links?|{_NEXT})\s+{_ADV}(?:belongs?|(?:is|are)\s+(?:stored|kept|part|inside)|sits?|lives?)\s+(?:(?:to|in|inside|of)\s+)?(?:(?:the|a)\s+)?(?:name|pointer|variable|{_PTR})\b(?![·’'])", ""),
    ("link", r"\b(?:every|each|a|any)\s+(?:node|box)\s+(?:has|holds|contains|needs)\s+(?:(?:two|2|three|several|many)\s+(?:arrows|links)\b|[^?!]{0,45}?\b(?:one|another|an? arrow)\s+(?:(?:that\s+)?(?:leads|points|goes)\s+)?(?:back\s+)?to\s+the\s+(?:(?:node|box|one)\s+before|previous))", ""),
    ("link", rf"(?:\b(?:arrows?|links?)(?:\s+(?:of|in|out of)\s+(?:a|the|every|each)\s+(?:node|box))?|{_NEXT})\s+{_ADV}(?:is|are|holds?|stores?|contains?|has|have)\s+{_ADV}(?:(?:the|a|an|its)\s+)?(?:numbers?|values?|index|position|data)\b", ""),
    ("link", rf"\b(?:values?|numbers?)\s+(?:(?:of|in)\s+the\s+(?:nodes?|box(?:es)?)\s+)?{_ADV}(?:(?:are|get|is|must be|have to be)\s+{_ADV}(?:swapped|exchanged|switched|copied|shifted)|(?:swap|switch|change)\s+places)\b|"
             r"\b(?:swap|exchang|switch)\w*\s+(?:(?:the|their|its|two|all|only)\s+)*(?:values?|numbers?)\b", ""),
    ("list", r"\b(?:can|could|may|able to|lets? you|possible to|allows? you to)\s+(?:\w+\s+)?(?:jump|skip|go|get|hop|move|access|reach)\w*\s+[^?!]{0,45}?(?:straight|directly|at once|immediately|right away|in one step)\b(?:\s+(?:in)?to\b)?"
             r"|\b(?:you|we|one)\s+(?:can\s+)?jump\s+(?:straight\s+|directly\s+|right\s+)?to\s+(?:any|every|the\s+(?:last|end|middle|tail|third|fourth))\b", "~\\b(?:arrays?|temp|names?|pointers?|curr|prev|saved|spare|next|second)\\b"),
    ("list", r"\blinked\s+lists?\s+(?:\w+\s+)?(?:lets?|allows?)\s+you\s+(?:to\s+)?(?:\w+\s+)?(?:jump|get|go|reach|access|read|pick)\b[^?!]{0,40}?\b(?:any|every|at once|directly|immediately|in one step)\b", ""),
    ("list", rf"\blinked\s+lists?\s+{_ADV}(?:(?:is|are)\s+{_ADV}(?:(?:an?|kind of|sort of)\s+)*arrays?\b|(?:works?|behaves?)\s+{_ADV}(?:exactly\s+)?like\s+an?\s+array)", ""),
    ("list", r"\b(?:nodes?|boxes|values?|linked lists?)\b[^?!]{0,40}?\b(?:side by side|next to each other|one (?:right )?after (?:the |an)other|in one (?:block|piece))\b[^?!]{0,12}?\bmemory\b|"
             r"\blinked\s+lists?\b[^?!]{0,30}?\b(?:side by side|next to each other)\b", "~\\barrays?\\b"),
    ("head", rf"\bhead\s+{_ADV}(?:is|was)\s+{_ADV}{_A_NODE}", ""),
    ("head", r"\bwalks?\b[^,?!]{0,20}?\b(?:does not|doesn[’']t|do not|don[’']t|never|need not)\s+(?:(?:have|need)\s+to\s+)?(?:start|begin)\w*\s+(?:at|from|with)\s+(?:the\s+)?(?:head|front|first)\b", "!"),
    ("head", rf"\bhead\b[^,?!]{{0,20}}?\b(?:marks?|remembers?|says?|shows?|tells?|is)\s+(?:you\s+)?(?:where\s+the\s+list\s+ends|the\s+end|the\s+last\s+node)\b", "o"),
    ("node", rf"\b(?:a|every|each|any)\s+node\s+{_ADV}is\s+{_ADV}(?:the\s+same\s+(?:thing\s+)?as\s+)?{_ADV}(?:(?:a|an|the)\s+)?(?:pointer|name|number|value|arrow|variable|label)\b(?!\s+(?:and|with|plus|together|\+))", ""),
    ("node", r"\b(?:a|every|each|any)\s+node\s+(?:(?:holds?|has|contains?)\s+(?:only|just)\s+(?:a|one|its|the)\s+(?:value|number)\b(?!\s+and\s+(?:an?|one|its|the)?\s*(?:arrow|link|next))|has\s+no\s+(?:arrow|value|number)\b)", "!"),
    ("node", r"\b(?:a|every|each|any)\s+node\s+(?:\w+\s+){1,3}(?:[^?!]{0,20}?\s)?two\s+(?:arrows|links)\b", ""),
    ("node", rf"\b(?:name|pointer|{_PTR})\b(?:\s+that\s+points\s+to\s+(?:a|the)\s+node)?\s+and\s+(?:the|its)\s+node\b[^,?!]{{0,25}}?\s+are\s+{_ADV}(?:the\s+same(?:\s+thing)?|one\s+thing)\b(?!\s+node)|\bnode\s+and\s+(?:the|its)\s+(?:name|pointer)\b[^,?!]{{0,30}}?\s+are\s+{_ADV}(?:the\s+same(?:\s+thing)?|one\s+thing)\b", "o"),
    ("node", rf"\bcreate ?node(?:\([^)]*\))?\s+{_ADV}(?:makes?\s+(?:a|the)\s+(?:new\s+)?(?:node|box)\s+and\s+)?{_ADV}(?:puts?|adds?|links?|joins?|inserts?|connects?|attach\w*|hangs?)\b", ""),
    ("node", rf"\bcreate ?node\b[^?!]{{0,40}}?\b(?:new\s+(?:node|box)|it)\s+{_ADV}(?:is|belongs)\s+{_ADV}(?:part\s+of|in|to)\s+the\s+list\b", "~\\bhead\\b|\\barrows?\\b|·next|\\buntil\\b|\\bonly (?:when|once|after)\\b"),
    ("walk", rf"\bwalks?\b[^,?!]{{0,25}}?\b{_ADV}(?:starts?|begins?)\s+(?:at|on|from)\s+(?:the\s+)?(?:end|last|back|tail)\b", _ITS_RUN),
    ("walk", r"\bcondition\b[^,?!]{0,30}?\b(?:is|gets)\s+(?:(?:only|just)\s+)?(?:checked|tested|looked at|read)\s+(?:(?:only|just)\s+)?once\b(?!\s+(?:more|again|per|for|in|every|each|before))|"
             r"\bloop\s+(?:looks? at|checks?|tests?|reads?)\s+(?:its|the)\s+condition\s+(?:(?:only|just)\s+)?once\b(?!\s+(?:more|again|per|for|in|every|each|before))", ""),
    ("walk", rf"(?<!·)\b(?:curr|temp|prev|slow|fast|[pqsft])\s*!=\s*null\b[^?!]{{0,45}}?\b(?:stops?|ends?|stands?|leaves?)\s+(?:\w+\s+){{0,2}}?(?:right\s+)?(?:on|at)\s+the\s+last\s+(?:node|box)\b|"
             r"(?<!·next)·next\s*!=\s*null\b[^?!]{0,45}?\b(?:goes|steps?|stepped|walks?|walked|runs?|moves?|moved|falls?|fallen|gone)\s+(?:\w+\s+)?(?:past|off|beyond|over)\s+the\s+(?:last|end)\b", "o"),
    ("before", r"\b(?:can|could|may|able to|lets? you|possible to)\s+(?:\w+\s+)?(?:go|walk|step|move|get|come)\s+(?:\w+\s+)?back(?:wards?)?\b(?=\s*$|\s*[.,!]|\s+(?:one|along|to\s+(?:the\s+(?:(?:node|one|box)\s+before|previous)|an?\s+earlier)))", "~\\b(?:prev|temp|names?|saved|spare|pointers?)\\b"),
    ("before", rf"\b(?:arrows?|links?)\b[^,?!]{{0,35}}?\s(?:leads?|points?|goes|go|works?|runs?)\s+{_ADV}(?:in\s+)?both\s+(?:directions|ways)\b|\b(?:arrows?|links?)\s+can\s+{_ADV}be\s+followed\s+(?:back|in both)|"
               r"\bcan\s+(?:also\s+)?follow\s+(?:an?|the|each|every)\s+arrows?\s+(?:back|in both)", ""),
    ("before", r"\b(?:have to|has to|must|should|needs? to)\s+(?:stand|stop|be|end)\s+(?:right\s+)?(?:on|at)\s+(?:that|the|this)\s+(?:node|box)\s+(?:itself\b|(?:that\s+)?(?:you|we)\s+(?:\w+\s+){1,3}(?:remove|delete|take out)\b)", ""),
    ("before", r"\b(?:remov|delet|tak)\w*\b[^?!]{0,30}?\b(?:stop|stand|end)\w*\s+(?:the\s+walk\s+)?(?:right\s+|exactly\s+)?(?:on|at)\s+(?:(?:that|the|this)\s+(?:very|same|exact)\s+(?:node|one)|(?:that|the|this)\s+node\s+itself)\b", ""),
    ("before", r"\bfollow\w*\s+(?:the|its|that|an)\s+(?:arrow|link)\s+back\b|\bgo\s+back\s+along\s+(?:the|its|an)\s+arrow\b", "~\\b(?:now|revers\\w*)\\b"),
    ("before", r"\b(?:node|one)\s+before(?:\s+(?:it|that))?\s+(?:needs?\s+no\s+change|(?:does\s+not|doesn[’']t)\s+(?:need\s+to\s+)?change|stays\s+(?:the\s+same|as\s+it\s+(?:is|was)))\b", "!"),
    ("reach", r"\barrows?\s+(?:do\s+not|don[’']t|does\s+not|doesn[’']t)\s+(?:really\s+)?matter\b", "!"),
    ("reach", rf"\b(?:never|not|n[’']t|cannot)\s+(?:meet|reach|visit|come\s+to|get\s+to)\b(?P<d>[^?!]{{0,50}}?\b(?:counts\s+as|is|belongs\s+to|stays)\s+{_ADV}(?:(?:a\s+)?part\s+of|in)\s+the\s+list)\b", "o"),
    ("reach", rf"{_NO_WAY_TO}(?P<d>[^,;?!]{{0,45}}?(?:,\s*(?:then\s+)?(?:its|the|that|this|it)\b[^,;?!]{{0,20}}?)?\s(?:is|are|gets?|has been|have been)\s+{_ADV}{_DELETED})", "o"),
    ("reach", rf"\bout of reach\s+{_ADV}(?:means?|is)\s+{_ADV}(?:the\s+same\s+(?:thing\s+)?as\s+|that\s+it\s+is\s+|it\s+is\s+)?(?:deleted|freed)\b", ""),
    ("order", r"\border\b[^,?!]{0,45}?\b(?:(?:does not|doesn[’']t|never|hardly)\s+(?:really\s+)?matter|is\s+(?:\w+\s+)?(?:a\s+matter\s+of\s+taste|up\s+to\s+you|irrelevant|unimportant|not\s+important))|\bno\s+(?:difference|matter)\s+(?:in\s+)?(?:which|what)\s+order\b", "!~\\b(?:these|those|the|of|both)\\s+two\\b"),
    ("order", r"\b(?:lines|steps|blocks)\s+can\s+(?:run|come|go|stand|be\s+\w+)\s+in\s+any\s+order\b|\bany\s+order\b[^,?!]{0,30}?\b(?:gives?|leads?|makes?|works?|is\s+(?:fine|ok|okay))\b", "~\\btwo\\b"),
    ("order", r"\b(?:every|each)\s+line\s+(?:starts?|works?|begins?)\s+(?:from|on|with)\s+the\s+(?:(?:original|first|old|starting)\s+list|list\s+as\s+it\s+(?:was|is)\s+(?:at|in)\s+the\s+(?:very\s+)?(?:beginning|start))\b", ""),
    ("order", r"\b(?:can|could|enough\s+to)\s+(?:\w+\s+)?(?:decide|judge|tell|say|check|see)\w*\b[^?!]{0,40}?\b(?:line|it)\b[^?!]{0,25}?\b(?:alone|by\s+itself|on\s+its\s+own)\b", ""),
    ("alias", rf"\b(?:mov|reassign|chang)\w*\s+(?:(?:the|a)\s+)?(?:one|either|first|{_PTR})(?:\s+(?:name|pointer|of\s+them|of\s+the\s+(?:two|names)))?\s+{_ADV}(?:mov|chang|affect|drag|pull)\w*\s+(?:(?:the\s+)?(?:other|second)|both|{_PTR})\b(?!·)", ""),
    ("alias", rf"{_EACH_TIME}\s+(?:(?:you|we)\s+move\s+)?(?:one|{_PTR})(?:\s+(?:name|pointer|of\s+them))?(?:\s+(?:moves|is moved))?\s*,?\s*(?:then\s+)?(?:the\s+(?:other|second)|{_PTR})(?:\s+(?:name|one|pointer))?\s+"
              r"(?:also\s+(?:moves?|changes?)|follows?|(?:moves?|changes?|goes)\s+(?:as well|too|along|with it))\b", ""),
    ("alias", rf"\btwo\s+(?:names|pointers)\b[^,?!]{{0,20}}?\s(?:means?|are|makes?|needs?|stand for)\s+(?:that\s+)?(?:there\s+are\s+)?two\s+(?:\w+\s+)?(?:nodes|boxes)\b", ""),
    ("alias", r"\b(?:second|another|new|spare|extra)\s+(?:name|pointer)\s+(?:\w+\s+)?(?:is|makes?|creates?|means?|gives?|needs?|there\s+is)\s+(?:a|another|one)\s+(?:(?:second|new|extra|more)\s+)*(?:node|box)\b", "o"),
    ("alias", r"\b(?:has|have|holds?|gets?)\s+(?:its|their)\s+own\s+cop(?:y|ies)\s+of\s+(?:the|a|that)\s+(?:\w+\s+)?(?:node|box|list)\b", ""),
    ("alias", rf"(?:=\s*{_PTR}|\bnames?)\s+{_ADV}(?:makes?|creates?|is|gives\s+you)\s+{_ADV}(?:a|another|an exact|one)\s+(?:(?:second|new|exact|full|extra)\s+)*(?:copy\s+of\s+(?:the|a|that|this|your)\s+(?:\w+\s+)?(?:node|list)|node)\b(?!\s*=)", "o"),
    ("alias", r"\b(?:second|other)\s+(?:name|one|pointer)\s+(?:still\s+)?(?:sees?|shows?|has|finds?|leads?\s+to|keeps?)\s+(?:the\s+)?(?:old|unchanged|original)\s+(?:arrow|value|node)\b", ""),
    ("save", rf"\b(?:temp|[pqt]|spare\s+name)\s+{_ADV}(?:is|holds?|has|gets?|stores?|keeps?|makes?|creates?)\s+{_ADV}(?:a|another|an|one)\s+(?:\w+\s+)?copy\s+of\s+(?:the|a|that|this|your)\s+(?:\w+\s+)?(?:node|box|list)\b", ""),
    ("save", rf"\bsaving\s+(?:(?:a|the|that|this)\s+node|it)(?:\s+in\s+(?:a\s+spare\s+name|temp))?\s+{_ADV}(?:makes?\s+a\s+copy|copies|creates?|takes?|removes?|cuts?|moves?|changes?|deletes?)\s+(?!nothing\b|no\b)", ""),
    ("save", rf"\bsave\s+(?:a|the|that|this)\s+node\b[^?!]{{0,25}}?,?\s*the\s+list\s+{_ADV}(?:changes|is\s+changed|gets\s+shorter)\b", ""),
    ("save", rf"\b(?:change|cut|move)\s+(?:the\s+)?(?:arrow|link|{_PTR})\b[^,?!]{{0,20}}?,?\s*(?:and\s+)?(?:only\s+)?then\s+save\b", ""),
    ("free", r"\b(?:calling\s+free|freeing)\b[^,?!]{0,20}?\s(?:takes?|removes?|cuts?|unlinks?)\s+(?:it|the\s+node|that\s+node)\s+(?:out\s+of|from)\s+the\s+list\b|\bfree(?:\([^)]*\))?\s+(?:takes?|removes?|cuts?|unlinks?)\s+(?:it|the\s+node|that\s+node|a\s+node)\s+(?:out\s+of|from)\s+the\s+list\b", ""),
    ("free", rf"\bfree(?:\([^)]*\))?\s+{_ADV}(?:repairs?|fix(?:es)?|changes?|updates?|redirects?|turns?|moves?|reconnects?)\s+(?:the|an|its|that|every|all|any)\s+(?:\w+\s+)?(?:arrows?|links?|names?|list|pointers?)\b", ""),
    ("free", rf"\bfree(?:\([^)]*\))?\s+{_ADV}(?:(?:sets?|makes?|turns?)\s+(?:(?:the|a|its)\s+)?(?:name|pointer|it|arrow|{_PTR})\s+(?:(?:to|into)\s+)?null|(?:removes?|deletes?|erases?|destroys?)\s+(?:the\s+)?(?:name|pointer|variable)\b)", ""),
    ("free", rf"\bafter\s+(?:free(?:\([^)]*\))?|(?:it|the node|a node|its memory)\s+(?:is|was|has been)\s+(?:freed|given back))\s*,?\s*(?:you|we|the\s+program)\s+(?:can|may|could)\s+{_ADV}(?:read|use|follow)\s+(?:(?:the|its|that)\s+)?(?:values?|numbers?|arrow|node|box|nextarrow|next)\b|"
             rf"\bfreed\s+(?:node|box)\s+(?:can|may)\s+{_ADV}be\s+{_ADV}(?:used|read|followed)\b", ""),
    ("free", rf"\bfree(?:\([^)]*\))?\s+{_ADV}(?:deletes?|frees?|removes?|clears?|gives?\s+back)\s+(?:the\s+(?:whole|entire|rest)|all|every)\b", ""),
    ("cycle", r"(?<!without )\ba\s+cycle\b[^?!]{0,50}?\b(?:ends?|reach\w*|meets?|finds?|hits?|comes?\s+to|gets?\s+to)\s+(?:(?:at|on|in|with)\s+)?null\b", "o"),
    ("cycle", rf"\bboth\s+(?:(?:names|pointers|of\s+them)\s+)?(?:move|walk|go|run)\w*\s+(?:(?:at|with)\s+)?the\s+same\s+(?:speed|pace)\b|\bslow(?:er\s+(?:one|name))?\s+{_ADV}(?:moves?|takes?|goes)\s+two\s+(?:nodes?|steps?)\b|"
              rf"\bfast(?:er\s+(?:one|name))?\s+{_ADV}(?:moves?|takes?|goes)\s+{_ADV}one\s+(?:node|step)\b(?!\s+more)", _ITS_RUN),
    ("cycle", r"\b(?:show|hold|have|has|see|on)\s+(?:the\s+)?(?:same|equal)\s+(?:numbers?|values?)\b[^?!]{0,50}?\bcycle\b", "o"),
    ("cycle", r"^(?=.*\b(?:cycle|loop|middle|half|halves|meet)\b).*?\bboth\s+(?:(?:names|pointers|of\s+them)\s+)?(?:move|take|go|walk)\s+one\s+(?:node|step)\b", _ITS_RUN),
    ("cycle", r"\b(?:jump|skip|hop|leap)\w*\s+(?:right\s+|straight\s+)?(?:over|past)\s+the\s+(?:slow\w*|other)\b|\bfast\w*\b[^?!]{0,60}?\b(?:jump|skip|hop|leap)\w*\s+(?:right\s+)?over\s+it\b", ""),
    ("cycle", r"\b(?:in|with|has|is)\s+a\s+cycle\b[^?!]{0,40}?\b(?:never|do not|don[’']t|cannot|can[’']t)\s+(?:ever\s+)?meets?\b(?!\s+null)", "!"),
    ("cycle", r"\bmeet(?:ing)?\s+(?:means?|is)\s+(?:that\s+)?(?:(?:seeing|finding|having|they\s+(?:see|have|hold))\s+)?(?:the\s+)?(?:same|equal)\s+(?:numbers?|values?)\b", ""),
    ("halves", rf"\bslow(?:er)?(?:\s+(?:one|name|pointer))?\s+{_ADV}(?:is|stands?|ends?\s+up|stops?|arrives?|lands?|has\s+(?:also\s+)?reached|reaches)\s+{_ADV}(?:(?:at|on)\s+)?the\s+(?:end|last)\b(?!\s+of\s+the\s+first)(?!\s+(?:(?:node|box)\s+)?of\s+the\s+first)", _ITS_RUN),
    ("halves", rf"\b(?:finding|knowing)\s+(?:where\s+)?the\s+middle(?:\s+is)?\s+{_ADV}(?:splits?|cuts?|divides?)\b|\b(?:middle\s+is\s+(?:known|found|reached)|(?:reach\w*|found|know|at)\s+the\s+middle)\s*,?\s*(?:then\s+)?the\s+list\s+is\s+{_ADV}(?:cut|split|divided)\b", "o" + _ITS_RUN),
    ("halves", rf"\bfast(?:er)?(?:\s+(?:one|name|pointer))?\s+{_ADV}(?:is|stands?|ends?\s+up|stops?|arrives?|lands?)\s+{_ADV}(?:at|on|in)\s+the\s+middle\b|\bboth\s+(?:(?:names|pointers)\s+)?(?:reach|(?:arrive|stop|are|stand|end)\s+(?:at|in))\s+the\s+middle\b", _ITS_RUN),
    ("base", rf"\b(?:list|half)\s+(?:with|of)\s+(?:only\s+)?one\s+node\s+{_ADV}(?:has to|must|needs to|should)\s+{_ADV}be\s+(?:sorted|split|cut)\b", ""),
    ("base", r"\b(?:one|single)\s+node\b[^,?!]{0,15}?\s(?:is\s+not|isn[’']t)\s+(?:yet\s+)?sorted\b|\bcalls\s+itself\s+(?:needs?\s+no|(?:does\s+not|doesn[’']t)\s+need\s+an?)\s+(?:\w+\s+)?(?:stop|case|end)\b", "!"),
    ("base", rf"\b(?:without\b[^?!]{{0,30}}?\bcase|calls\s+itself)\b(?P<d>[^?!]{{0,30}}?\b(?:end|stop|finish|run\s+out)\w*\s+{_ADV}(?:by\s+(?:itself|themselves)|anyway|on\s+(?:its|their)\s+own))\b", ""),
    ("base", rf"\b(?:base\s+case|the\s+stop)\s+{_ADV}(?:sorts\b(?!\s+(?:nothing|no)\b)|does\s+the\s+sorting)|\b(?:base\s+case|the\s+stop)\b[^,:?!]{{0,20}}?\bwhere\s+the\s+(?:(?:list|half)\s+(?:\w+\s+)?(?:gets|is)\s+sorted|sorting\s+happens)\b|\bwithout\s+(?:a|the)\s+base\s+case\b(?P<d>[^?!]{{0,30}}?\b(?:once|fine|anyway|still\s+works?))\b", ""),
    ("merge", rf"\bmerg\w*\s+{_ADV}(?:makes?|creates?|needs?)\s+(?:(?:an?\s+)?(?:\w+\s+)?cop(?:y|ies)|new\s+nodes)\b|\bmerg\w*\s+{_ADV}copies\s+(?:every|the|all|each)\b|\b(?:new\s+nodes|copies)\s+(?:are|get)\s+{_ADV}(?:made|created)\s+for\s+the\s+(?:merged|joined|result)", ""),
    ("merge", r"\b(?:take|hang|choose|pick|put|attach)\w*\s+(?:always\s+)?the\s+(?:larger|bigger|greater|largest|biggest)\b|\b(?:larger|bigger|greater)\b[^,?!]{0,25}?\s(?:(?:goes|comes|is\s+(?:taken|hung|attached))\s+(?:to\s+the\s+result\s+)?first|(?:is|gets)\s+(?:hung|attached|added|put)\s+(?:behind|to)\s+the\s+result)\b", _ITS_RUN + "|\\b(?:after|behind\\s+the\\s+(?:smaller|other)|later|last|back)\\b"),
    ("merge", r"\b(?:look|search|go|compare)\w*\s+(?:(?:through|at)\s+)?(?:all|every)\s+(?:of\s+)?(?:the\s+)?nodes?\s+(?:of|in)\s+both\b|\bcompare\w*\s+(?:all|every)\s+(?:of\s+)?(?:the\s+)?(?:nodes?|numbers?|values?)\b", ""),
    ("merge", rf"\b(?:compar\w*|merg\w*)\b[^?!]{{0,20}}?\bboth\s+lists\s+{_ADV}(?:move|go|step|advance)\w*\b|\bevery\s+node\b[^?!]{{0,40}}?\bcompared\s+with\s+(?:every|all|each)\b", _ITS_RUN),
    ("dummy", rf"\bdummy(?:\s+node)?\s+{_ADV}(?:(?:is|becomes|stays|remains)\s+{_ADV}(?:a\s+)?(?:real\s+)?part\s+of\s+(?:the|your)\s+(?:\w+\s+)?(?:answer|result|list)|(?:is|stays|remains)\s+{_ADV}in\s+the\s+(?:(?:final|finished|merged|real)\s+list|answer|result))\b", _ITS_RUN),
    ("dummy", rf"\b(?:list|answer|result)\s+{_ADV}(?:begins?|starts?)\s+(?:at|with|on|from)\s+the\s+dummy\b(?![·’'])", _ITS_RUN),
    ("dummy", rf"\b0\s+in(?:side)?\s+the\s+dummy(?:\s+node)?\s+{_ADV}(?:is|counts\s+as|becomes)\s+{_ADV}(?:a|the|one)\s+(?:\w+\s+)?(?:value|number)\s+(?:of|in)\s+(?:the|your)\b|\bdummy(?:\s+node)?\s+{_ADV}(?:holds|has|stores|contains)\s+(?:a|the)\s+(?:real|first)\s+(?:value|number)\b", ""),
    ("dummy", rf"\bdummy(?:\s+node)?\s+{_ADV}(?:is\s+{_ADV}(?:the|a)\s+(?:(?:first|last|real)\s+)+(?:node|part|value)\s+(?:of|in)\s+the\s+(?:\w+\s+)?(?:answer|result|list)|(?:goes|is|stands|comes|belongs)\s+(?:at|to)\s+the\s+(?:very\s+)?end)\b", _ITS_RUN),
    ("dummy", r"\b0\s+in(?:side)?\s+the\s+dummy\b[^?!]{0,20}?\b(?:compared|sorted|counted)\b|\bthat\s+0\s+(?:becomes|is)\s+(?:the|a)\s+(?:first\s+)?(?:value|number|node)\s+(?:of|in)\s+the\b|\breturn\s+(?:the\s+)?dummy\s+(?:node\s+)?itself\b", ""),
    ("place", r"\b(?:insert|remov|delet|chang|put|add)\w*\b[^?!]{0,40}?\bposition\s+(\d+)\b[^?!]{0,40}?\b(?:stops?|stands?)\b[^?!]{0,20}?\bposition\s+\1\b|\bsteps\b[^?!]{0,20}?\bthe\s+same\s+as\s+the\s+position\b[^?!]{0,20}?\b(?:change|insert|remove|delete)\b|"
              r"\blist\s+(?:of|with)\s+(?:(?:two|2)\b[^?!]{0,25}?\blast\b[^?!]{0,15}?\bposition\s+(?:two|2)|(?:three|3)\b[^?!]{0,25}?\blast\b[^?!]{0,15}?\bposition\s+(?:three|3)|(?:four|4)\b[^?!]{0,25}?\blast\b[^?!]{0,15}?\bposition\s+(?:four|4))\b", ""),
    ("place", r"\b(?:positions?|counting|you|we|the\s+count)\s+(?:(?:are\s+counted|counts?|starts?|begins?|counting)\s+)+(?:from|at|with)\s+(?:1|one)\b(?!\s+(?:node|step|box|name))", ""),
    ("place", rf"\b(?:head|the\s+first\s+(?:node|box))\s+{_ADV}(?:stands|is|has|sits)\s+(?:(?:at|on)\s+)?position\s+(?:1|one)\b|\bfirst\s+position\s+is\s+(?:1|one)\b", ""),
    ("place", r"\bwalk\b[^,?!]{0,20}?\bstops?\s+(?:right\s+)?(?:on|at)\s+the\s+(?:position|place)\s+itself\b", _ITS_RUN),
    ("keep", r"\b(?:fine|ok|okay|allowed|no\s+problem|all\s+right)\s+(?:if|when|that|to)\b[^?!]{0,40}?\b(?:need\b[^?!]{0,30}?\b(?:out\s+of\s+reach|lost|unreachable|nothing\s+(?:lead|point)\w*)|los(?:e|ing)\s+(?:a|the)\s+node\b[^?!]{0,20}?\bneed)\b", "o<"),
    ("keep", r"\bbroken\b[^,?!]{0,30}?,\s*(?:then\s+)?(?:the|your)\s+(?:code|program|line|order)\s+(?:must\s+be|is|has\s+to\s+be)\s+(?:\w+\s+)?(?:wrong|incorrect)\b", ""),
    ("keep", r"\bmay\s+(?:lose|be\s+lost|be\s+out\s+of\s+reach)\b[^?!]{0,40}?\b(?:as\s+long\s+as|for\s+a\s+moment)\b", ""),
    ("keep", r"\b(?:enough|only\s+(?:have|need)\s+to)\b[^,?!]{0,30}?\b(?:check|look)\w*\b[^,?!]{0,20}?\b(?:at\s+the\s+(?:very\s+)?end|after\s+the\s+last\s+line)\b|\bonly\s+the\s+(?:final|last|finished)\s+(?:list|state)\s+(?:matters|counts)\b", "o"),
    ("keep", r"\bstill\s+need\s+(?:does\s+not|doesn[’']t)\s+(?:have|need)\s+to\s+be\s+reachable\b", "!"),
    # one frame for each further fact of the catalog: its own words turned round, in whatever order they stand
    ("pointer", r"\bchang\w*\s+(?:an|the|its)\s+arrow\b[^?!]{0,40}?\b(?:pointers?|names?)\b[^,?!]{0,35}?\s(?:moves?|follows?|changes?)\b", ""),
    ("link", r"·next\s*=\s*\w+\s+(?:(?:only|just)\s+)*(?:moves|changes)\s+(?:only\s+)?(?:the\s+)?(?:name|pointer)\b", "o"),
    ("link", r"\barrows?\s+(?:(?:play|have)\s+no\s+(?:part|role)|(?:are|is)\s+not\s+needed)\b|\blinked\s+list\b[^?!]{0,50}?\b(?:no|without)\s+arrows\b", "!"),
    ("list", r"\b(?:you|we|walks?|it)\s+(?:\w+\s+)?(?:enters?|starts?|begins?)\b[^?!]{0,25}?\b(?:from|at)\s+the\s+(?:back|end|last\s+node|tail)\b", _ITS_RUN),
    ("null", rf"\b(?:name|pointer|{_PTR})\s+(?:is|holds|has|points\s+to)\s+null\b[^?!]{{0,20}}?\b(?:can|may)\s+{_ADV}(?:ask|read|use|follow|get|look)\b[^?!]{{0,30}}?\b(?:next|nextarrow|value|arrow|number)\b", "o"),
    ("null", r"\b(?:leads?|points?|goes)\s+to\s+null\b[^?!]{0,20}?\b(?:there\s+(?:are|is)|comes?)\s+(?:still\s+)?(?:more|another|one\s+more|other)\s+nodes?\b", "o"),
    ("head", rf"(?:\bhead\s*=|\bmov\w*\s+head\b|\bhead\s+(?:moves|is\s+moved)\b)[^?!]{{0,50}}?\blist\b[^?!]{{0,20}}?\bstill\s+(?:begins?|starts?)\s+(?:at|on|with|in)\s+the\s+same\b", "o"),
    ("head", rf"\bhead\b[^?!]{{0,12}}?{_EACH_TIME}\s+it\s+(?:is\s+)?mov\w*\s*,\s*the\s+(?:arrows?|nodes?|first\s+node)\b[^?!]{{0,30}}?\b(?:chang\w*|rewritten|moves?|follows?)\b", "o"),
    ("node", r"\b(?:second|another)\s+(?:name|pointer)\b[^?!]{0,40}?\btwo\s+nodes\b", "o"),
    ("walk", r"\b(?:go(?:es|ing)?|runs?|continues?|walks?|steps?)\b[^?!]{0,30}?\b(?:while|as\s+long\s+as)\s+(?:the|its)\s+condition\s+is\s+(?:false|not\s+true)\b|\bstops?\s+(?:when|once|as\s+soon\s+as)\s+(?:the\s+condition|it)\s+(?:is|becomes|turns)\s+true\b", "<"),
    ("walk", rf"\bcondition\b[^,?!]{{0,25}}?\bonly\s+after\b|·next\s*!=\s*null\b[^?!]{{0,40}}?\b(?:until|when|once)\s+{_PTR}\s+(?:is|becomes)\s+null\b", "o"),
    ("walk", r"\bno\s+difference\s+which\s+condition\b", "!"),
    ("before", r"\bstand\w*\s+on\s+the\s+node\s+(?:that\s+)?(?:you|we)\s+(?:want|have)\s+to\s+\w+\b[^?!]{0,30}?\bcan\s+(?:still\s+)?(?:get|reach|change|use)\b[^?!]{0,25}?\barrow\b", "o"),
    ("before", r"\bfollow\w*\s+(?:(?:the|its|all)\s+)*arrows\s+back(?:wards?)?\b", "~\\b(?:now|revers\\w*)\\b"),
    ("reach", rf"{_NO_WAY_TO}(?P<d>(?:(?!\bbut\b|\bunless\b|\bif\b)[^;:?!]){{0,45}}?\b(?:can|may)\s+(?:(?:still|always|easily|simply)\s+)+(?:find|reach|get|use|be\s+(?:found|reached|used)))\b", "o"),
    ("reach", r"\b(?:in\s+reach|reachable|safe)\b[^?!]{0,20}?\beven\s+(?:after|when|if|though|without)\b[^?!]{0,35}?\b(?:no|last|nothing|only)\b", "o<"),
    ("order", r"\b(?:safe|fine|ok|okay)\s+to\s+(?:overwrite|change|cut)\b[^?!]{0,40}?\b(?:then|afterwards|later|and)\b[^?!]{0,20}?\bsave\b", "o"),
    ("order", rf"\b(?:{_PTR}|names?|pointers?|arrows?|lists?|half)\b[^,?!]{{0,25}}?\b(?:automatically|by\s+itself|by\s+themselves|on\s+its\s+own)\b", ""),
    ("alias", r"\btwo\s+(?:names|pointers)\s+(?:can\s+never|cannot|can[’']t|never)\s+(?:point|lead|be)\b[^?!]{0,12}?\b(?:same|one)\s+node\b", "!"),
    ("alias", r"\b(?:names|pointers|two|they)\b[^,?!]{0,20}?\bare\s+(?:then\s+)?(?:tied|glued|bound)\s+together\b|\bwhat(?:ever)?\s+happens\s+to\s+(?:the\s+)?one\s+(?:also\s+)?happens\s+to\s+the\s+other\b", ""),
    ("save", rf"(?<![·\w])(?:curr|temp|prev|slow|fast|[pqst])\s*=\s*[\w·]+\s+{_ADV}(?:changes|cuts|shortens)\s+(?:the\s+)?list\b", "o"),
    ("save", r"\b(?:don[’']t|do\s+not|no)\s+need\s+(?:to\s+save|(?:for\s+)?a\s+spare\s+name)\b[^?!]{0,40}?\b(?:overwrit|chang|cut)\w*\s+the\s+(?:only|last)\b|\bremembers?\s+the\s+old\s+arrow\b", "!"),
    ("free", r"\b(?:give|giving)\b[^,?!]{0,20}?\bmemory\b[^,?!]{0,12}?\bfirst\b|\bfree\s+(?:it|the\s+node)\s+first\b|^first\s+(?:free|give\s+back)\b", ""),
    ("cycle", r"(?<!without )\ba\s+cycle\b[^?!]{0,45}?\b(?:runs?|falls?|steps?|goes|walks?|gets?|reach\w*|comes?)\s+(?:(?:off|to|past|at)\s+)?the\s+end\b", "o"),
    ("cycle", r"\b(?:loop|cycle)\b[^?!]{0,40}?\b(?:never|cannot|can[’']t)\s+(?:ever\s+)?(?:land|stand|catch|be\s+on)\b", "!"),
    ("base", r"\b(?:can|may|could|fine\s+to|ok(?:ay)?\s+to)\s+(?:\w+\s+)?(?:leave\s+out|skip|drop|do\s+without)\s+the\s+(?:base\s+case|check\s+for\s+an?\s+(?:empty|short|one))\b", ""),
    ("base", r"\b(?:empty|one-node|single-node)\s+list\s+(?:is\s+not|isn[’']t)\s+(?:yet\s+)?sorted\b", "!"),
    ("merge", r"\b(?:rest|what\s+is\s+left|remaining\s+nodes)\b[^,?!]{0,30}?\b(?:has|have|needs?|must)\s+(?:to\s+)?(?:still\s+)?be\s+sorted\b", ""),
    ("merge", r"\b(?:move|go|step|moving|stepping)\s+(?:\w+\s+){0,4}?in\s+both\s+lists\b", _ITS_RUN),
    ("dummy", r"\bfirst\s+(?:real\s+)?node\b[^?!]{0,30}?\b(?:special|different|own)\s+way\b|\bdummy\b[^?!]{0,50}?\bextra\s+0\b", _ITS_RUN),
    ("place", r"\bposition\s+(?:tells|says|shows)\s+(?:you\s+)?where\s+the\s+walk\s+(?:\w+\s+)?(?:stops?|ends?)\b|\bposition\s+0\s+is\s+(?:the\s+\w+\s+\w+\s+)?(?:in\s+front\s+of|before)\s+(?:head|the\s+(?:first|list))\b", ""),
    ("pointer", rf"\b(?:pointers?|{_PTR})\b[^,?!]{{0,20}}?\s(?:sits?|lives?|is|are)\s+(?:stored\s+)?inside\s+(?:the|a|every|each)\s+(?:\w+\s+)?node\b", "~\\bnode\\s+inside\\b"),
    ("link", rf"\b(?:writ|chang|sett)\w*\s+(?:to\s+)?(?:(?:a|the)\s+)?(?:{_NEXT}|arrow)\s+(?:(?:only|just)\s+)*(?:moves|changes)\s+(?:only\s+)?(?:a|the)\s+name\b", ""),
    ("link", rf"\bchang\w*\s+(?:(?:a|an|the)\s+)?(?:{_NEXT}|arrow)\s+(?:can\s+never|cannot|can[’']t|never)\s+(?:take|remove|bring|add)\w*\b", "!"),
    ("list", r"\bnodes?\b[^,?!]{0,15}?\b(?:have\s+to|has\s+to|must|need\s+to|are|get)\s+(?:be\s+)?mov(?:e|ed)\s+(?:over|up|down|along|by\s+one)\b", "~\\barrays?\\b"),
    ("before", r"\b(?:stop|stand|end)s?\s+(?:the\s+walk\s+)?(?:right\s+)?on\s+the\s+node\s+(?:that\s+)?(?:you|we)\s+(?:want|have|are\s+going)\s+to\s+(?:delete|remove|take\s+out)\b", _ITS_RUN + "|\\b(?:when|once|feels?)\\b"),
    ("before", r"\barrow\b[^?!]{0,30}?\bchange\b[^?!]{0,20}?\b(?:in|inside|of|out\s+of)\s+the\s+node\s+(?:that\s+)?(?:you|we)\s+(?:are\s+(?:deleting|removing)|(?:want|have)\s+to\s+(?:delete|remove|take\s+out))\b", ""),
    ("reach", rf"\b(?:can|may)\s+(?:(?:still|always)\s+)+(?:find|reach|get\s+to|use)\s+(?:a|the|that|any)\s+node\b[^,;?!]{{0,10}}?{_NO_WAY_TO}", "<"),
    ("reach", r"\bstart\w*\s+at\s+the\s+(?:last\s+node|end)\b[^?!]{0,20}?\bback\s+to\s+(?:head|the\s+(?:front|first))\b", ""),
    ("order", r"\bsame\s+list\b[^?!]{0,20}?\b(?:whatever|whichever|no\s+matter|in\s+any)\b[^?!]{0,15}?\border\b", "<"),
    ("order", r"\b(?:can|may)\s+(?:\w+\s+)?(?:change|overwrite|cut)\b[^?!]{0,40}?\bfirst\b[^?!]{0,10}?\b(?:and|then)\b[^?!]{0,20}?\bsave\b", ""),
    ("alias", r"\btwo\s+names\b[^,?!]{0,10}?\balways\s+(?:stay|point|lead|are|remain)\b", ""),
    ("alias", r"\bother\s+name\s+(?:does\s+not|doesn[’']t|never|will\s+not|won[’']t)\s+(?:see|show|notice)s?\b", "!"),
    ("save", r"\bsav\w*\s+(?:(?:a|the|that|this)\s+)?(?:next\s+|second\s+)?node\b[^,?!]{0,12}?\s(?:already\s+)?(?:changes|cuts)\s+the\s+list\b", ""),
    ("cycle", r"\bsame\s+(?:numbers?|values?)\b[^?!]{0,25}?\b(?:means?|shows?)\b[^?!]{0,25}?\bcycle\b", "o"),
    ("keep", r"\blos(?:e|ing)\b[^?!]{0,30}?\bfor\s+a\s+moment\b[^?!]{0,15}?\bis\s+(?:fine|ok|okay|normal)\b|\bonly\s+(?:have|need)\s+to\s+check\b[^?!]{0,30}?\b(?:once|after\s+the\s+last|at\s+the\s+end)\b", ""),
    ("keep", r"\bstill\s+need\s+may\s+have\s+nothing\s+(?:lead|point)", "o!"),
    ("keep", r"\breachable\s+from\s+head\s+(?:itself|only)\b", "o"),
)]
# one word for what has several, so that the table needs only that one
_SAME_WORD = tuple((re.compile(rf"\b(?:{rx})\b", re.I), word) for rx, word in (
    ("box|element", "node"), ("boxes|elements", "nodes"), ("label|variable", "name"), ("labels|variables", "names"),
    ("is standing|is sitting", "stands"), ("(?:rewir|rearrang|redirect|alter|modif|updat)(?:es|s|ies)", "changes"), ("get(?:s)? (?:rewired|rearranged|redirected|altered|modified|updated)", "change"),
    ("drags|pulls|carries|takes(?= (?:the|its) (?:first )?node (?:along|with))", "moves"), ("drag|pull|slide|shift|advance", "move"), ("dragging|pulling|sliding|shifting|advancing", "moving"),
    ("one and the same(?: thing)?|exactly the same(?: thing)?", "the same"), ("another (?:way|word|name) (?:to (?:write|say)|of (?:writing|saying)|for)", "the same as"),
    ("(?:one step |a step |one node )?(?:forward|along)(?= (?:changes|moves))", ""),
))
_DENIED = re.compile(r"\b(?:not|never|no|nothing|none|neither|nor|cannot|nobody|nowhere|without|instead of|rather than|impossible)\b|n[’']t\b", re.I)
_NONE_OF_IT = re.compile(r"\s+(?:nothing|none|no)\b", re.I)      # "deletes nothing"
# where what was denied before does not reach any more
_BREAK = re.compile(r"[,;:()—–]|\b(?:but|although|though|while|whereas|because|so|yet)\b|\band\s+(?=(?:null|head|it|the|a|an)\b)", re.I)
# somebody else's mistake, told as one: "it is easy to think that …", "you might think …", "if NULL were …"
_MIX_UP = re.compile(r"\b(?:mistake|mix-?up|wrong|false|untrue|not true|misunderstanding|trap|tempting|easy|idea)\b[^,;?!]{0,30}?\b(?:think|believe|say|assume|that|is|to)\s*(?:that\s+)?[“\"‘']?$|"
                     r"\b(?:people|students|beginners|many|some|others|you)\s+(?:(?:might|may|could|often|sometimes|first|also)\s+)*(?:think|thought|believe|assume|say|said|wrote)\s+(?:that\s+)?[“\"‘']?$|"
                     r"\b(?:if|suppose|imagine|pretend|as if|whether)\s+(?:that\s+)?$", re.I)
_CALLED_WRONG = re.compile(r"^[”\"’'.]*\s*(?:is|would be)\s+(?:wrong|false|not (?:true|right|so)|a (?:common\s+)?(?:mistake|mix-?up))\b", re.I)
# the name stands behind one of these: the sentence is about something else ("the node whose arrow leads to NULL is the last node")
_OBJECT = re.compile(r"\b(?:to|at|on|onto|into|is|be|holds?|hits?|meets?|reach\w*|with|by|past|after|before|from|of|in|becomes?|gets?|sees?|finds?|through|behind|like)\s+(?:the\s+|a\s+)?$|[=·]\s*$", re.I)
_DOING = re.compile(r"(?:tak|hang|choos|pick|put|attach|look|search|go|compar|stand|stop|chang|cut|mov|sav|remov|delet|jump|follow|treat|think|see|swap|exchang|switch|insert|add|free(?:ing)|calling|"
                    r"finding|knowing|setting|pointing|can|could|may|reassign)\w*\b", re.I)          # "you have to take the larger one"
_PRONOUN = re.compile(r"^(?:and\s+|so\s+|here\s+)?(?:it|that|this)\s+(?=(?:is|counts|has|holds)\b)", re.I)


def contradicts(text: str | None) -> str | None:
    """The idea a sentence in it gets wrong, whoever wrote it: it says of lists in general what the
    catalog rules out. Explicit statements only, one sentence at a time. None is not a proof that all is true."""
    text = re.sub(r"`next`(?:\s+arrows?)?|\bnext\s+arrows?\b|\b(?:arrow|link|pointer)\s+called\s+`?next`?", "nextarrow", text or "", flags=re.I).replace("`", "").replace("**", "").replace("->", ".")
    for rx, word in _SAME_WORD:
        text = rx.sub(word, text)
    before = ""
    for s in re.split(r"(?<=[.!?;])[”\"’')]*\s+|\n+", text):
        s = re.sub(r"(?<=\w)\.(?=\w)", "·", s.strip())
        asked, said, before = s.endswith("?"), before, s
        if not s or asked:
            continue
        who = _PRONOUN.match(s)                                 # "… leads to NULL. It is another node."
        if who and re.search(r"\bnull\W*$", said, re.I):
            s = f"NULL {s[who.end():]}" if re.match(rf"\w+\s+{_ADV}(?:{_ONE_MORE}|{_VALUE})", s[who.end():], re.I) else s
        elif who and re.match(r"\W*null\b", said, re.I):
            s = f"NULL {s[who.end():]}"
        for topic, rx, how in _FALSE:
            how, _, unless = how.partition("~")
            if unless and re.search(unless, s, re.I):
                continue
            for m in rx.finditer(s):
                lead = s[:m.start()]
                if "o" not in how and not _DOING.match(m.group()) and _OBJECT.search(lead) or _MIX_UP.search(lead) or _CALLED_WRONG.match(s[m.end():]):
                    continue
                if "!" not in how:
                    begin = max((b.end() for b in _BREAK.finditer(lead)), default=0)
                    if _DENIED.search(m.group("d") if "d" in rx.groupindex and m.group("d") else lead[begin:] if "<" in how else s[begin:m.end()]) or _NONE_OF_IT.match(s[m.end():]):
                        continue
                return topic
    return None
