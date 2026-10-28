import torch
import torch.nn as nn

#DKT 모델 로드
class DKT(nn.Module):
    def __init__(self, num_items, emb_dim, hidden_dim, num_layer, dropout=0.2):
      super().__init__()

      #문제 embedding(벡터화) 객체
      self.item_emb = nn.Embedding(num_items, emb_dim)
      #개념 embedding 객체
      # self.concept_emb = nn.Embedding(num_concepts, emb_dim)
      #정답 embedding 객체
      self.answer_emb = nn.Embedding(3, emb_dim)

      #GRU(신경망) - 정보 압축 및 학생의 상태 정리하여 hidden state 생성
      #dropout=0.2 추가하여 조금 덜 확신하게 만들기
      self.gru = nn.GRU(
          # emb_dim * 3,
          emb_dim * 2,
          hidden_dim,
          num_layers=num_layer,
          batch_first=True,
          dropout=dropout if num_layer > 1 else 0.0
      )

      #output layer(GRU 결과를 각 문제 맞출 확률로 변환)
      self.fc = nn.Linear(hidden_dim, 1)


    #예측 함수
    # def forward(self, item, concept, answer):
    def forward(self, item,  answer):

      #문제와 정답여부를 벡터로 변환
      item_e = self.item_emb(item)
      # concept_e = self.concept_emb(concept)
      ans_e = self.answer_emb(answer)
      #두 벡터 연결
      # x = torch.cat([item_e, concept_e, ans_e], dim=-1)
      x = torch.cat([item_e,  ans_e], dim=-1)

      h, _ = self.gru(x) #GRU 통과시켜 학생의 학습 상태 업데이트
      out = self.fc(h).squeeze(-1) #각 문제 맞출 확률 계산
      return out


    #hidden state 추출 함수
    def get_hidden(self, item, answer):

      #문제와 정답여부를 벡터로 변환
      item_e = self.item_emb(item)
      # concept_e = self.concept_emb(concept)
      ans_e = self.answer_emb(answer)
      #두 벡터 연결
      x = torch.cat([item_e, ans_e], dim=-1)

      h, hidden = self.gru(x) #GRU 통과시켜 학생의 학습 상태 업데이트
      return hidden



