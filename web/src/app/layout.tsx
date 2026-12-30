import type { Metadata } from "next"
import localFont from "next/font/local"
import "@/styles/globals.css"
import "@/styles/finance.css"
import { ThemeProvider } from "@/providers/theme-provider"
import { AppShell } from "@/components/finance/app-header"

const geistSans = localFont({ src: "../../public/fonts/GeistVF.woff", variable: "--font-geist-sans", weight: "100 900" })
const geistMono = localFont({ src: "../../public/fonts/GeistMonoVF.woff", variable: "--font-geist-mono", weight: "100 900" })

export const metadata: Metadata = {
  title: "Housebooks",
  description: "Your household’s money in one private place.",
  icons: { icon: "/favicon.svg" },
  robots: { index: false, follow: false },
}

export const dynamic = "force-dynamic"

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className={`${geistSans.variable} ${geistMono.variable} antialiased touch-manipulation`}>
        <ThemeProvider attribute="class" defaultTheme="dark" themes={["dark", "light"]} enableSystem={false} disableTransitionOnChange>
          <AppShell>{children}</AppShell>
        </ThemeProvider>
      </body>
    </html>
  )
}
