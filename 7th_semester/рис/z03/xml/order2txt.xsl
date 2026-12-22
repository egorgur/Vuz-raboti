<?xml version="1.0" encoding="UTF-8"?>
<xsl:stylesheet version="1.0"
    xmlns:xsl="http://www.w3.org/1999/XSL/Transform"
    xmlns:o="http://example.com/order">
  <xsl:output method="text" encoding="UTF-8"/>

  <xsl:template match="/o:Order">
    <xsl:text>Заказ: </xsl:text><xsl:value-of select="o:OrderId"/>
    <xsl:text>&#10;Клиент: </xsl:text><xsl:value-of select="o:Customer"/>
    <xsl:text>&#10;Сумма: </xsl:text>
    <xsl:choose>
      <xsl:when test="o:Total"><xsl:value-of select="format-number(o:Total, '0.00')"/></xsl:when>
      <xsl:otherwise><xsl:call-template name="sum"/></xsl:otherwise>
    </xsl:choose>
    <xsl:text>&#10;Товары:&#10;</xsl:text>
    <xsl:for-each select="o:Items/o:Item">
      <xsl:text>- </xsl:text><xsl:value-of select="o:ProductId"/>
      <xsl:text> x</xsl:text><xsl:value-of select="o:Quantity"/>
      <xsl:text> = </xsl:text>
      <xsl:value-of select="format-number(o:Quantity * o:Price, '0.00')"/>
      <xsl:text>&#10;</xsl:text>
    </xsl:for-each>
  </xsl:template>

  <!-- сумма позиций без Total: рекурсия, т.к. в XSLT 1.0 нет sum() от произведений -->
  <xsl:template name="sum">
    <xsl:param name="items" select="o:Items/o:Item"/>
    <xsl:param name="acc" select="0"/>
    <xsl:choose>
      <xsl:when test="$items">
        <xsl:call-template name="sum">
          <xsl:with-param name="items" select="$items[position() &gt; 1]"/>
          <xsl:with-param name="acc" select="$acc + $items[1]/o:Quantity * $items[1]/o:Price"/>
        </xsl:call-template>
      </xsl:when>
      <xsl:otherwise><xsl:value-of select="format-number($acc, '0.00')"/></xsl:otherwise>
    </xsl:choose>
  </xsl:template>
</xsl:stylesheet>
