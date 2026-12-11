import { BrowserRouter, Link, NavLink, Route, Routes } from "react-router-dom";
import { ShoppingBasket } from "lucide-react";
import Home from "./pages/Home";
import ProductDetail from "./pages/ProductDetail";
import Basket from "./pages/Basket";
import Sources from "./pages/Sources";
import Assistant from "./pages/Assistant";
import { useBasket } from "./basket";

const navClass = ({ isActive }: { isActive: boolean }) =>
  `rounded-lg px-3 py-1.5 text-sm ${isActive ? "bg-brand-50 font-medium text-brand-700" : "text-stone-600 hover:text-ink"}`;

function BasketLink() {
  const n = useBasket().length;
  return <NavLink to="/basket" className={navClass}>Basket{n > 0 ? ` (${n})` : ""}</NavLink>;
}

export default function App() {
  return (
    <BrowserRouter>
      <header className="sticky top-0 z-10 border-b border-stone-200 bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3">
          <Link to="/" className="flex items-center gap-2 text-lg font-bold">
            <ShoppingBasket className="h-6 w-6 text-brand-500" /> HofPreis
          </Link>
          <nav className="flex gap-1">
            <NavLink to="/" end className={navClass}>Compare</NavLink>
            <BasketLink />
            <NavLink to="/assistant" className={navClass}>Assistant</NavLink>
            <NavLink to="/sources" className={navClass}>Data sources</NavLink>
          </nav>
        </div>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/product/:id" element={<ProductDetail />} />
          <Route path="/basket" element={<Basket />} />
          <Route path="/sources" element={<Sources />} />
          <Route path="/assistant" element={<Assistant />} />
        </Routes>
      </main>
      <footer className="border-t border-stone-200 py-6 text-center text-xs text-stone-500">
        HofPreis · course project · Prices from open datasets, see <Link to="/sources" className="underline">Data sources</Link>
      </footer>
    </BrowserRouter>
  );
}
