import pandas as pd
import pickle
from pyBKT.models import Model
from dkt import DKT


def extract_mastery():

    #경로
    BKT_PATH = "back/models/bkt_model.pkl"
    DATA_PATH = "data/sample/bkt_dkt_test.csv"

    #BKT 로드
    with open(BKT_PATH, 'rb') as f:
        bkt_model = pickle.load(f)


    df = pd.read_csv(DATA_PATH)
    bkt_input = df[['learnerID', 'knowledgeTag', 'answerCode', 'Timestamp']].copy() #학생들의 개념별 mastery 측정용

    bkt_input = bkt_input.rename(columns={
        'learnerID': 'user_id',
        'knowledgeTag': 'skill_name',
        'answerCode': 'correct',
    })

    bkt_input['skill_name'] = bkt_input['skill_name'].astype(str)

    pred = bkt_model.predict(data=bkt_input)

    # 학생-개념별 마지막 mastery 추출
    mastery_df = (
        pred
        .groupby(['user_id', 'skill_name'])['state_predictions']
        .last()
        .reset_index()
    )

    # knowledgeTag와 자료형 맞추기
    mastery_df['skill_name'] = mastery_df['skill_name'].astype(int)

    return mastery_df

mastery_df = extract_mastery()
mastery_df.to_pickle("mastery_df.pkl")

mastery_df = pd.read_pickle("mastery_df.pkl")

print(mastery_df.shape)
print(mastery_df.head())
print(mastery_df.isnull().sum())