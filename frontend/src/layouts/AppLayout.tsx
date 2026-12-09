import { Outlet, useLocation } from "react-router-dom";
import { Header } from "@/components/navigation/Header";
import { Sidebar } from "@/components/navigation/Sidebar";
import { useAppContext } from "@/contexts/AppContext";

export function AppLayout() {
  const { density } = useAppContext();
  const location = useLocation();
  const isChatRoute =
    location.pathname === "/" || location.pathname === "/workspace";

  return (
    <div className="min-h-screen flex bg-surface-950 text-slate-100 studio-grid-bg">
      <Sidebar />
      <div className="flex-1 flex flex-col min-w-0">
        <Header />
        {isChatRoute ? (
          <main className="flex-1 flex flex-col min-h-0 w-full">
            <Outlet />
          </main>
        ) : (
          <main
            className={`flex-1 max-w-[1400px] w-full mx-auto ${
              density === "compact" ? "p-3 sm:p-5" : "p-4 sm:p-6 lg:p-8"
            }`}
          >
            <Outlet />
          </main>
        )}
      </div>
    </div>
  );
}
