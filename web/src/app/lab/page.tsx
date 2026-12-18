import type { Metadata } from "next";
import dashboard from "@/components/dashboard.module.css";
import { Panel } from "@/components/Panel";
import { SiteHeader } from "@/components/SiteHeader";
import styles from "./lab.module.css";

export const metadata: Metadata = { title: "고장 실험 | TrueUp" };

// docs/design.md 12절과 같아야 한다
const FAULTS = [
  ["F1", "앱이 꺼짐", "둘 다 잡음"],
  ["F2", "첫 화면 404", "둘 다 잡음"],
  ["F3", "사진 AI가 402를 줘서 임시 계산으로 대체", "TrueUp만"],
  ["F4", "뉴스 AI가 늘 같은 답을 줌", "TrueUp만"],
  ["F5", "뉴스 AI가 500을 줌", "TrueUp만"],
  ["F6", "뉴스 AI 응답이 매우 느림", "TrueUp만"],
  ["F7", "사진 AI 3개 중 1개만 고장", "놓칠 수 있음"],
  ["F8", "점수가 그럴듯하지만 틀림", "놓칠 것"],
  ["F9", "같은 답이 절반 정도만 나옴", "일부만"],
  ["F10", "DB 연결 끊김", "해 봐야 앎"],
] as const;

const METHODS = [
  ["고장마다 두 방식을 10번씩", "한 번 돌릴 때마다 DB를 새로 만듦"],
  ["접속만 확인", "첫 화면이 200인지만 봄"],
  ["TrueUp", "첫 화면, 뉴스 같은 답, 뉴스 값, 사진 값을 한 묶음으로 봄"],
  ["내 컴퓨터에서만 실험", "TruthLens를 커밋 하나로 고정하고, 바깥 AI는 가짜 서버로 바꿈"],
] as const;

export default function LabPage() {
  return (
    <>
      <SiteHeader current="lab" />
      <div className={dashboard.banner} data-kind="note">
        <strong>아직 실험 전</strong>
        <span>실험이 끝나면 두 방식이 잡은 횟수가 여기에 나온다.</span>
      </div>
      <main className={dashboard.main}>
        <p className={styles.intro}>
          TruthLens에 고장 10가지를 일부러 내고, 접속만 확인하는 방식과 TrueUp이 각각 몇 번 잡는지
          비교한다.
        </p>
        <div className={`${dashboard.row} ${styles.row}`}>
          <Panel title="일부러 낼 고장" className={dashboard.wide}>
            <table className={`${dashboard.table} ${styles.table}`}>
              <thead>
                <tr>
                  <th scope="col">번호</th>
                  <th scope="col">고장</th>
                  <th scope="col">실험 전 예상</th>
                </tr>
              </thead>
              <tbody>
                {FAULTS.map(([id, fault, guess]) => (
                  <tr key={id}>
                    <th scope="row" className="mono">
                      {id}
                    </th>
                    <td>{fault}</td>
                    <td className={dashboard.quiet}>{guess}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
          <div className={dashboard.side}>
            <Panel title="실험 방법">
              <ul className={styles.methods}>
                {METHODS.map(([name, detail]) => (
                  <li key={name}>
                    <strong>{name}</strong>
                    {detail}
                  </li>
                ))}
              </ul>
            </Panel>
          </div>
        </div>
        <p className={styles.caveat}>고장을 직접 골랐기 때문에 일반적인 성능으로 볼 수는 없음.</p>
      </main>
    </>
  );
}
