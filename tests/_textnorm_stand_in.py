"""임시 대역 — 001-N4 합류 때 삭제한다.

001-N5(발행)와 001-N4(계산·문자 정규화)가 병렬로 돌아, 이 워크트리에는 아직
``yakdong_rx.textnorm``이 없다. 발행·도형 모듈은 약속된 이름과 시그니처
(``textnorm.nfc(value) -> str``, NFC 정규화만 하고 공백은 자르지 않음)로 import한다.
진짜 모듈이 있으면 아무것도 하지 않는다.
"""

import sys
import types
import unicodedata

try:
    import yakdong_rx.textnorm  # noqa: F401
except ImportError:
    _stand_in = types.ModuleType("yakdong_rx.textnorm")
    _stand_in.nfc = lambda value: unicodedata.normalize("NFC", str(value))
    sys.modules["yakdong_rx.textnorm"] = _stand_in
    import yakdong_rx

    yakdong_rx.textnorm = _stand_in
