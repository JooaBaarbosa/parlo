import { expect, test } from "@playwright/test"

// Same trick as flow.spec.ts: the demo allows 3 visitors per IP per day and the e2e backend trusts
// X-Forwarded-For, so each run uses its own fake address.
const fakeIp = () => `10.${Math.floor(Math.random() * 255)}.${Math.floor(Math.random() * 255)}.${1 + Math.floor(Math.random() * 253)}`
test.use({ extraHTTPHeaders: { "X-Forwarded-For": fakeIp() } })

test("writing flow: send, rewrite, skip, submit the task, finish, see scoreboard and task in the report", async ({
  page,
}) => {
  await page.goto("/")
  await page.getByRole("button", { name: "Experimentar a demo" }).click()

  await expect(page.getByRole("heading", { name: "Nova sessão" })).toBeVisible()
  await page.getByRole("radio", { name: "Escrita" }).check()
  await page.getByRole("radio", { name: /Conversa informal/ }).check()
  await page.getByLabel("Nível").selectOption({ label: "Iniciante" })
  await page.getByRole("button", { name: "Começar" }).click()

  await expect(page.getByRole("heading", { name: "Conversa informal" })).toBeVisible()
  await expect(page.getByText(/Item 1 de \d+/)).toBeVisible()

  // First sentence: the fake provider corrects "I is" to "I am".
  await page.getByLabel("Seu texto em inglês").fill("I is happy")
  await page.getByRole("button", { name: "Enviar" }).click()
  await expect(page.getByText("Precisa de ajuste")).toBeVisible()
  const corrections = page.getByRole("list", { name: "Correções" })
  await expect(corrections.locator("del")).toHaveText("I is")
  await expect(corrections.locator("strong")).toHaveText("I am")
  await expect(page.getByText("Correção automática da demonstração.")).toBeVisible()

  // Rewrite: second attempt, and no more rewrites afterwards.
  await page.getByRole("button", { name: "Reescrever" }).click()
  await page.getByLabel("Seu texto em inglês").fill("I am happy")
  await page.getByRole("button", { name: "Enviar" }).click()
  await expect(page.getByText("Seu texto (tentativa 2)")).toBeVisible()
  await expect(page.getByText("Correto", { exact: true })).toBeVisible()
  await expect(page.getByRole("button", { name: "Reescrever" })).toHaveCount(0)

  // Move on and skip the remaining sentences until the final task.
  await page.getByRole("button", { name: "Próximo" }).click()
  const taskMarker = page.getByText(/Entre \d+ e \d+ palavras/)
  for (let i = 0; i < 10 && !(await taskMarker.isVisible()); i++) {
    await page.getByRole("button", { name: "Pular" }).click()
  }
  await expect(taskMarker).toBeVisible()

  await page.getByLabel("Seu texto em inglês").fill("I is at home and I am happy today")
  await page.getByRole("button", { name: "Enviar" }).click()
  await expect(page.getByText("Precisa de ajuste")).toBeVisible()

  await page.getByRole("button", { name: "Encerrar e ver relatório" }).click()
  await expect(page.getByRole("heading", { name: /^Relatório:/ })).toBeVisible()
  await expect(page.getByRole("heading", { name: "Palavras-alvo" })).toBeVisible()
  await expect(page.getByRole("heading", { name: "Tarefa", level: 2 })).toBeVisible()
  await expect(page.getByRole("heading", { name: "Tentativa 1" })).toBeVisible()
  await expect(page.getByText("I is at home and I am happy today")).toBeVisible()
})
