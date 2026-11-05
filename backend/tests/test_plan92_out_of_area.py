import pytest
from app.usecases.planning.out_of_area import PLACES, known_place, outside_origin


@pytest.mark.parametrize('text,label', [('秋田駅です。車で行きます','秋田駅'), ('秋田市内','秋田市'), ('Ａｋｉｔａ Station','秋田駅'), ('アキタエキ','秋田駅'), ('出発地を仙台にして','仙台')])
def test_dictionary(text, label):
    assert known_place(text) == label


def test_bbox_and_local_names():
    assert len(PLACES) == 25
    assert all(not (38.80 <= lat <= 39.55 and 139.70 <= lon <= 140.40) for label, lat, lon, *_ in PLACES if label != '庄内空港')
    assert known_place('秋田県立大学本荘キャンパス') is None
    assert outside_origin('未知試験駅', bare=True) == '未知試験駅'
    assert outside_origin('仙台に行きたい') is None
