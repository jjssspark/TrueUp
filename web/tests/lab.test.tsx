import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import LabPage from "@/app/lab/page";

const html = renderToStaticMarkup(<LabPage />);

test("고장 10개와 예상을 보여준다", () => {
  const body = html.split("<tbody>")[1]!.split("</tbody>")[0]!;
  expect(body.match(/<tr>/g)).toHaveLength(10);
  expect(body).toContain("해 봐야 앎");
  expect(html).toContain("아직 실험 전");
});

test("아직 재지 않은 숫자를 보여주지 않는다", () => {
  const text = html.replace(/<[^>]+>/g, " ");
  expect(text).not.toMatch(/\d+\s*\/\s*(10|30|100)/);
});
