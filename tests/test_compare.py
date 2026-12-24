from tests.helpers import ANALYSIS
from tiktok_research.compare import Pair, compare
from tiktok_research.schema import VideoAnalysis


def make(hook):
    return VideoAnalysis.model_validate({**ANALYSIS, "hook_type": hook})


def pairs(total, outlier_hits, control_hits, channels=3):
    return [
        Pair(f"c{i % channels}", make("ưu đãi" if i < outlier_hits else "khác"),
             make("ưu đãi" if i < control_hits else "khác"))
        for i in range(total)
    ]


def offer(items):
    return next(f for f in compare(items) if f.feature == "Hook: ưu đãi")


def test_worth_trying_needs_every_threshold():
    assert offer(pairs(20, 8, 4)).worth_trying  # đúng 20 điểm phần trăm
    assert not offer(pairs(20, 8, 5)).worth_trying
    assert not offer(pairs(19, 8, 0)).worth_trying
    assert not offer(pairs(20, 7, 0)).worth_trying
    assert not offer(pairs(20, 8, 0, channels=2)).worth_trying


def test_feature_common_to_both_groups_is_not_a_finding():
    same = next(f for f in compare(pairs(20, 8, 4)) if f.feature == "CTA: giỏ hàng")
    assert (same.outliers, same.controls, same.worth_trying) == (20, 20, False)
