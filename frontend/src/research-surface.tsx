import React from "react";
import ReactDOM from "react-dom/client";
import { SurfaceShadowPage } from "./pages/surface-shadow-page";
import "./styles.css";
import "./surface-shadow.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode><SurfaceShadowPage /></React.StrictMode>,
);
