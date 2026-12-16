// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import { useState, useMemo } from "react";
import type { ReactNode } from "react";
import { useNavigate, useLocation } from "react-router-dom";
import { ButtonBase, SwipeableDrawer, List, ListItem, Divider, IconButton } from "@mui/material";
import MenuIcon from "@mui/icons-material/Menu";
import CloseIcon from "@mui/icons-material/Close";
import SettingsOutlinedIcon from "@mui/icons-material/SettingsOutlined";
import SettingsIcon from "@mui/icons-material/Settings";
import PersonOutlineIcon from "@mui/icons-material/PersonOutlineOutlined";
import PersonIcon from "@mui/icons-material/Person";
import ChatBubbleOutlineIcon from "@mui/icons-material/ChatBubbleOutlineOutlined";
import ChatBubbleIcon from "@mui/icons-material/ChatBubble";
import { Authenticated } from "@/contexts/AuthContext";
import { useSession } from "@/contexts/SessionContext";
import { useCurrentView } from "@/hooks/useCurrentView";
import { useBreakpoint } from "@/hooks/useBreakpoint";
import { documentationLink } from "@/constants/documentation";
import { STRINGS } from "@/constants/strings";
import ConfigurationModal from "@/components/ConfigurationModal/ConfigurationModal";
import SupportModal from "@/components/SupportModal/SupportModal";
import DocumentationButton from "./DocumentationButton/DocumentationButton";
import DocsOutlinedIcon from "./DocumentationButton/DocsOutlinedIcon";
import ModeDropdown from "./ModeDropdown/ModeDropdown";
import styles from "./Header.module.css";

interface NavItem {
  key: string;
  label: string;
  ariaLabel: string;
  icon: ReactNode;
  activeIcon: ReactNode;
  active: boolean;
  onClick: () => void;
}

const drawerSx = {
  "& .MuiDrawer-paper": {
    width: "280px",
    background: "var(--color-surface)",
    borderLeft: "1px solid var(--color-border)",
    padding: "16px 0",
  },
} as const;

function Header() {
  const navigate = useNavigate();
  const location = useLocation();
  const view = useCurrentView();
  const { resetSession } = useSession();
  const { isMobile } = useBreakpoint();
  const [configOpen, setConfigOpen] = useState(false);
  const [supportOpen, setSupportOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const docLink = documentationLink();
  const modeDisabled = view !== null && view !== "wizard";

  const navItems: NavItem[] = useMemo(() => [
    {
      key: "config",
      label: "Configuration",
      ariaLabel: "Configuration",
      icon: <SettingsOutlinedIcon className={styles.headerIcon} />,
      activeIcon: <SettingsIcon className={styles.headerIcon} />,
      active: configOpen,
      onClick: () => { setConfigOpen(true); setDrawerOpen(false); },
    },
    {
      key: "user",
      label: "Profile",
      ariaLabel: "User information",
      icon: <PersonOutlineIcon className={styles.headerIcon} />,
      activeIcon: <PersonIcon className={styles.headerIcon} />,
      active: location.pathname === "/user",
      onClick: () => { void navigate("/user"); setDrawerOpen(false); },
    },
    {
      key: "support",
      label: "Support",
      ariaLabel: "Support",
      icon: <ChatBubbleOutlineIcon className={styles.headerIcon} />,
      activeIcon: <ChatBubbleIcon className={styles.headerIcon} />,
      active: supportOpen,
      onClick: () => { setSupportOpen(true); setDrawerOpen(false); },
    },
  ], [configOpen, supportOpen, location.pathname, navigate]);

  return (
    <>
      <header className={styles.header}>
        <div className={styles.logo}>
          <a
            href="/home"
            onClick={(e) => {
              if (
                e.button !== 0 ||
                e.metaKey ||
                e.ctrlKey ||
                e.shiftKey ||
                e.altKey
              ) {
                return;
              }
              e.preventDefault();
              resetSession();
              void navigate("/home");
            }}
          >
            KUMOSS
          </a>
        </div>

        {isMobile ? (
          <>
            <IconButton
              onClick={() => setDrawerOpen(true)}
              className={styles.menuButton}
              aria-label="Open navigation menu"
            >
              <MenuIcon />
            </IconButton>
            <SwipeableDrawer
              anchor="right"
              open={drawerOpen}
              onOpen={() => setDrawerOpen(true)}
              onClose={() => setDrawerOpen(false)}
              sx={drawerSx}
            >
              <div className={styles.drawerHeader}>
                <IconButton
                  onClick={() => setDrawerOpen(false)}
                  aria-label="Close navigation menu"
                >
                  <CloseIcon />
                </IconButton>
              </div>
              <Divider />
              <List className={styles.drawerContent}>
                <ListItem className={styles.drawerItem}>
                  <ModeDropdown disabled={modeDisabled} />
                </ListItem>
                <Divider />
                {navItems.map((item) => (
                  <ListItem
                    key={item.key}
                    className={styles.drawerItem}
                    onClick={item.onClick}
                  >
                    <ButtonBase className={styles.iconButton} aria-label={item.ariaLabel}>
                      {item.active ? item.activeIcon : item.icon}
                    </ButtonBase>
                    <span className={styles.drawerLabel}>{item.label}</span>
                  </ListItem>
                ))}
                {docLink && (
                  <ListItem
                    className={styles.drawerItem}
                    onClick={() => {
                      window.open(docLink.url, "_blank", "noopener,noreferrer");
                      setDrawerOpen(false);
                    }}
                  >
                    <ButtonBase className={styles.iconButton} aria-label={STRINGS.documentation.label}>
                      {docLink.iconUrl ? (
                        <img src={docLink.iconUrl} alt="" className={styles.headerIcon} />
                      ) : (
                        <DocsOutlinedIcon className={styles.headerIcon} />
                      )}
                    </ButtonBase>
                    <span className={styles.drawerLabel}>{STRINGS.documentation.label}</span>
                  </ListItem>
                )}
              </List>
            </SwipeableDrawer>
          </>
        ) : (
          <div className={styles.rightSection}>
            <Authenticated>
              <ModeDropdown disabled={modeDisabled} />
              <div className={styles.separator} />
              {navItems.map((item) => (
                <ButtonBase
                  key={item.key}
                  onClick={item.onClick}
                  className={styles.iconButton}
                  aria-label={item.ariaLabel}
                >
                  {item.active ? item.activeIcon : item.icon}
                </ButtonBase>
              ))}
              <DocumentationButton />
            </Authenticated>
          </div>
        )}
      </header>
      {configOpen && (
        <ConfigurationModal onClose={() => setConfigOpen(false)} />
      )}
      {supportOpen && <SupportModal onClose={() => setSupportOpen(false)} />}
    </>
  );
}

export default Header;
