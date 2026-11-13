import { expect, test } from "@playwright/test"

// Same trick as flow.spec.ts: the demo allows 3 visitors per IP per day and the e2e backend trusts
// X-Forwarded-For, so each run uses its own fake address.
const fakeIp = () => `10.${Math.floor(Math.random() * 255)}.${Math.floor(Math.random() * 255)}.${1 + Math.floor(Math.random() * 253)}`
test.use({ extraHTTPHeaders: { "X-Forwarded-For": fakeIp() } })

test("reading flow: open a book, see a gloss, turn the page, resume from page 2, see the Gutenberg credit", async ({
  page,
}) => {
  // Reading needs no login: the book list is public. Everything stays in the same page (same localStorage).
  await page.goto("/")
  await page.getByRole("link", { name: "Leitura" }).click()
  await expect(page.getByRole("heading", { name: "Leitura", level: 1 })).toBeVisible()

  const book = page.getByRole("listitem").filter({ hasText: "A Small Tale" })
  await book.getByRole("link", { name: "Começar" }).click()

  await expect(page.getByRole("heading", { name: "A Small Tale" })).toBeVisible()
  await expect(page.getByText(/Página 1 de \d+/)).toBeVisible()

  // Hover a glossed word: the fake provider answers "<form> (demonstração)".
  const word = page.locator(".gloss-word").first()
  const form = ((await word.textContent()) ?? "").toLowerCase()
  await word.hover()
  await expect(page.getByRole("tooltip")).toContainText("(demonstração)")
  await expect(page.getByRole("tooltip")).toContainText(form)

  await page.getByRole("link", { name: /Próxima/ }).click()
  await expect(page.getByText(/Página 2 de \d+/)).toBeVisible()

  await expect(page.locator(".reader-credit")).toContainText("Jane Tester, A Small Tale")
  await expect(page.getByRole("link", { name: "Project Gutenberg" })).toHaveAttribute(
    "href",
    /gutenberg\.org/,
  )

  await page.getByRole("link", { name: "Leitura" }).click()
  await expect(
    page.getByRole("listitem").filter({ hasText: "A Small Tale" }).getByRole("link", { name: "Continuar na página 2" }),
  ).toBeVisible()
})
