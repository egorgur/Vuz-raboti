module Cipher
  ( CipherMode (..),
    vigenereEncrypt,
    vigenereDecrypt,
    substitutionEncrypt,
    substitutionDecrypt,
    invertTable,
    makeTable,
    validateKey,
  )
where

import Data.Char (chr, isAsciiLower, isAsciiUpper, ord)
import Data.Maybe (fromMaybe)

-- Тип режима шифрования (АТД-«перечисление»)

data CipherMode = Encrypt | Decrypt
  deriving (Eq, Show)

isAsciiLetter :: Char -> Bool
isAsciiLetter c = isAsciiUpper c || isAsciiLower c

keyShift :: Char -> Int
keyShift c
  | isAsciiUpper c = ord c - ord 'A'
  | isAsciiLower c = ord c - ord 'a'
  | otherwise = 0

shiftChar :: Int -> Char -> Char
shiftChar n c
  | isAsciiUpper c = chr ((ord c - ord 'A' + n) `mod` 26 + ord 'A')
  | isAsciiLower c = chr ((ord c - ord 'a' + n) `mod` 26 + ord 'a')
  | otherwise = c

vigenereCipher :: Int -> String -> String -> String
vigenereCipher sign key text
  | null shifts = text
  | otherwise = go (cycle shifts) text
  where
    shifts = map keyShift (filter isAsciiLetter key)
    go _ [] = []
    go (k : rest) (c : cs)
      | isAsciiLetter c = shiftChar (sign * k) c : go rest cs
      | otherwise = c : go (k : rest) cs
    go [] cs = cs

-- берёт список сдвигов ключа
-- берёт текст
-- идёт по тексту посимвольно
-- если символ — буква, шифрует его и переходит к следующему сдвигу
-- если символ — пробел/цифра/знак, оставляет его как есть и не тратит букву ключа

-- Публичные функции Виженера

vigenereEncrypt :: String -> String -> String
vigenereEncrypt = vigenereCipher 1

vigenereDecrypt :: String -> String -> String
vigenereDecrypt = vigenereCipher (-1)

-- Шифр подстановки

substitutionEncrypt :: [(Char, Char)] -> String -> String


substitutionEncrypt table = map (\c -> fromMaybe c (lookup c table))

-- map применяет лямбду к каждому символу.
-- lookup ищет замену для c, fromMaybe c берёт
-- найденную замену либо оставляет c, если замены нет.
-- Лямбда \c -> ... — анонимная функция; \ вводит параметр.


invertTable :: [(Char, Char)] -> [(Char, Char)]
-- Обращение таблицы: меняем местами «откуда» и «куда».

invertTable = map (\(a, b) -> (b, a))

-- Дешифрование подстановки = шифрование по обратной таблице.

substitutionDecrypt :: [(Char, Char)] -> String -> String
substitutionDecrypt table = substitutionEncrypt (invertTable table)

-- Дешифрование = подстановка по обращённой таблице.


-- Построение таблицы и валидация

makeTable :: String -> String -> Either String [(Char, Char)]
--   Either String [(Char,Char)] — либо ошибка-строка, либо готовая таблица.

makeTable from to
  | length from /= length to =
      Left "Substitution alphabets must have equal length"
-- обработка граничного случая «несовпадение длин при подстановке».
  | otherwise = Right (zip from to)
-- zip from to попарно соединяет символы в список пар

validateKey :: String -> Either String ()
-- Валидация ключа Виженера. При успехе ок/ошибка

validateKey key
  | null key = Left "Key must not be empty"
  | all isAsciiLetter key = Right ()
  -- all p xs — истинно, если предикат `p` выполнен для всех элементов
  | otherwise = Left "Key must contain only letters"
