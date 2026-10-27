import "./globals.css";
export const metadata = {
  title: "Assessment Cloud",
  description: "Offline learning, connected.",
};
export default function Layout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
