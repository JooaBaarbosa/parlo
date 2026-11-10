import { expect, test } from "@playwright/test"

// The demo allows 3 visitors per IP per day. The e2e backend trusts X-Forwarded-For, so each run
// uses its own fake address and can be repeated without hitting the limit.
const fakeIp = () => `10.${Math.floor(Math.random() * 255)}.${Math.floor(Math.random() * 255)}.${1 + Math.floor(Math.random() * 253)}`
test.use({ extraHTTPHeaders: { "X-Forwarded-For": fakeIp() } })

test("demo flow: start demo, pick small-talk beginner, send \"I is happy\", see correction, finish, see report", async ({
  page,
}) => {
  await page.goto("/")
  await page.getByRole("button", { name: "Experimentar a demo" }).click()

  await expect(page.getByRole("heading", { name: "Nova sessão" })).toBeVisible()
  await page.getByRole("radio", { name: /Conversa informal/ }).check()
  await page.getByLabel("Nível").selectOption({ label: "Iniciante" })
  await page.getByRole("button", { name: "Começar" }).click()

  await expect(page.getByRole("heading", { name: "Conversa informal" })).toBeVisible()
  await page.getByLabel("Sua mensagem em inglês").fill("I is happy")
  await page.getByRole("button", { name: "Enviar" }).click()

  const corrections = page.getByRole("list", { name: "Correções" })
  await expect(corrections).toBeVisible()
  await expect(corrections.locator("del")).toHaveText("I is")
  await expect(corrections.locator("strong")).toHaveText("I am")

  await page.getByRole("button", { name: "Encerrar e ver relatório" }).click()
  await expect(page.getByRole("heading", { name: /^Relatório:/ })).toBeVisible()
  await expect(page.getByRole("heading", { name: "Palavras-alvo" })).toBeVisible()
  await expect(page.getByRole("heading", { name: "Correções", level: 2 })).toBeVisible()
})
