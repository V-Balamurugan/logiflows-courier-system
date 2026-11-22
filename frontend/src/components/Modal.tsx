import React, { useEffect } from 'react';
import { X } from 'lucide-react';

interface ModalProps {
  isOpen: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
  maxWidth?: 'sm' | 'md' | 'lg' | 'xl' | '2xl';
}

export const Modal: React.FC<ModalProps> = ({
  isOpen,
  onClose,
  title,
  children,
  maxWidth = 'lg',
}) => {
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    if (isOpen) {
      document.body.style.overflow = 'hidden';
      window.addEventListener('keydown', handleKeyDown);
    }
    return () => {
      document.body.style.overflow = 'unset';
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const maxWidthClasses = {
    sm: 'max-w-sm',
    md: 'max-w-md',
    lg: 'max-w-lg',
    xl: 'max-w-xl',
    '2xl': 'max-w-2xl',
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#1D1B18]/50 dark:bg-black/70 backdrop-blur-2xs animate-in fade-in duration-200">
      <div
        className={`bg-[#FBF8F2] dark:bg-[#232521] rounded-2xl w-full ${maxWidthClasses[maxWidth]} border border-[#DDD3C5] dark:border-[#342F28] overflow-hidden transform transition-all animate-in zoom-in-95 duration-200 text-[#25231F] dark:text-[#EFE6D6]`}
        style={{ boxShadow: 'var(--shadow-editorial)' }}
      >
        <div className="flex items-center justify-between px-6 py-4 border-b border-[#DDD3C5] dark:border-[#342F28] bg-[#F4EFE7] dark:bg-[#1E201C]">
          <h3 className="text-base font-bold font-mono tracking-tight text-[#25231F] dark:text-[#EFE6D6]">{title}</h3>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg border border-[#DDD3C5] dark:border-[#342F28] bg-[#FBF8F2] dark:bg-[#2D302A] text-[#777168] dark:text-[#A3998B] hover:text-[#25231F] dark:hover:text-[#EFE6D6] transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="p-6 max-h-[80vh] overflow-y-auto">{children}</div>
      </div>
    </div>
  );
};
