from app import list_tasks

def test_list_tasks():
    assert list_tasks([" study "]) == ["[1] study"]
