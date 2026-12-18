import json
import uuid
import pytest
from sqlalchemy import select, update
from service import auth, database as db, research as r
from service.worker import Worker, PageError

def html(data, header=""):
    return '<!doctype html><meta charset="utf-8">'+header+'<script id="__NEXT_DATA__" type="application/json">'+json.dumps(data)+'</script>'


def search_html(number, ids, keyword="floor lamp", maximum=3):
    items=[dict(usItemId=iid,name="Product "+iid,price=123,rating=dict(averageRating=4.5,numberOfReviews=20)) for iid in ids]
    data=dict(props=dict(pageProps=dict(initialData=dict(searchResult=dict(itemStacks=[dict(layoutEnum="GRID",items=items)],
        paginationV2=dict(maxPage=maximum))),initialSearchQueryVariables=dict(page=number,query=keyword,sort="best_seller"))),query=dict(q=keyword,sort="best_seller"))
    return html(data,"<header>Los Angeles, 90060</header>")


def review_html(iid, number, maximum=2):
    reviews=dict(reviewsWithTextCount=2,totalReviewCount=20,averageOverallRating=4.5,
        customerReviews=[dict(reviewId="review"+str(number),reviewSubmissionTime="2026-01-0"+str(number))],
        pagination=dict(totalPages=maximum,pages=[dict(num=number,active=True)]))
    return html(dict(page="/reviews/product/[id]",query=dict(id=iid,page=str(number)),
        props=dict(pageProps=dict(initialData=dict(product=dict(id="internal-uuid"),reviews=reviews)))))


@pytest.fixture
def work(tmp_path,test_database_url):
    engine=db.make_engine(test_database_url)
    db.initialize(engine)
    uid=str(uuid.uuid4())
    with engine.begin() as c:
        c.execute(db.users.insert().values(id=uid,username="testuser",password_hash=auth.hash_password("fixture-password!"),
            role="user",enabled=True,created_at=auth.now(),settings=r.DEFAULTS))
    worker=Worker(engine,tmp_path/"profiles")
    yield worker,engine,uid
    engine.dispose()


def test_server_cannot_execute_browser_jobs(work):
    worker,engine,uid=work
    with engine.begin() as c:
        key,_=r.ensure_keyword(c,uid,"bed")
        rid=r.enqueue(c,uid,[key],r.settings({"collector_mode":"headless"}))[0]
    assert worker.next_job() is None
    with pytest.raises(PageError,match="已停用"):
        worker.process(uid,rid)
    with engine.connect() as c:
        run=r.load_run(c,uid,rid)
        assert run["status"]=="queued" and run["options"]["collector_mode"]=="extension"

def test_scheduler_skips_disabled_and_recovers_due_plan(work):
    worker,engine,uid=work
    with engine.begin() as c:
        key,_=r.ensure_keyword(c,uid,"floor lamp")
        c.execute(update(db.keywords).where(db.keywords.c.id==key["id"]).values(schedule_kind="interval",schedule_value="1",next_run_at="2020-01-01T00:00:00.000Z"))
        c.execute(update(db.users).where(db.users.c.id==uid).values(enabled=False))
    worker.schedules()
    with engine.connect() as c:
        assert not c.execute(select(db.runs)).first()
    worker.last_schedule=0
    with engine.begin() as c:
        c.execute(update(db.users).where(db.users.c.id==uid).values(enabled=True))
    worker.schedules()
    with engine.connect() as c:
        run=c.execute(select(db.runs)).mappings().one()
        assert run["data"]["source"]=="scheduled"
        assert c.execute(select(db.keywords.c.next_run_at)).scalar()>auth.now()
