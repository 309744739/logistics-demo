import React from "react";
import ReactDOM from "react-dom/client";
import { ConfigProvider, App as AntApp } from "antd";
import zhCN from "antd/locale/zh_CN";
import App from "./App";
import "./style.css";
import "./redesign.css";
import "./lifestyle.css";
import "./workspace.css";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ConfigProvider
      button={{ autoInsertSpace: false }}
      locale={zhCN}
      theme={{
        token: {
          colorPrimary: "#527B91",
          colorInfo: "#247FAF",
          colorLink: "#247FAF",
          colorSuccess: "#328C79",
          colorWarning: "#BC8744",
          colorError: "#C86661",
          borderRadius: 16,
          fontFamily: 'Inter, "Microsoft YaHei", sans-serif',
          colorText: "#425F6C",
          colorTextSecondary: "#8DA1AA",
          colorBorder: "#E6ECE9",
          colorBgLayout: "#F6F5F1",
          controlHeight: 40,
        },
        components: {
          Table: {
            headerBg: "#F1F8FC",
            headerColor: "#688699",
            cellPaddingBlock: 18,
            rowHoverBg: "#F1F9FD",
          },
          Button: { primaryShadow: "none" },
        },
      }}
    >
      <AntApp>
        <App />
      </AntApp>
    </ConfigProvider>
  </React.StrictMode>,
);
